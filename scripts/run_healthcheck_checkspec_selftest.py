#!/usr/bin/env python3
"""Selftest for run_all_checks CheckSpec compatibility."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import json
import importlib.machinery
import importlib.util
import io
import marshal
import os
from pathlib import Path
import py_compile
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest import mock

SOURCE = Path(__file__).resolve().with_name("run_all_checks.py.source")
LOADER = importlib.machinery.SourceFileLoader("run_all_checks_source", str(SOURCE))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
if SPEC is None:
    raise RuntimeError(f"cannot load healthcheck source: {SOURCE}")
run_all_checks = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = run_all_checks
LOADER.exec_module(run_all_checks)
CheckSpec = run_all_checks.CheckSpec
PlatformCommand = run_all_checks.PlatformCommand
normalize_check_spec = run_all_checks.normalize_check_spec
run_named_checks = run_all_checks.run_named_checks

TRACKED_PYTHON_SOURCE = SOURCE.with_name("run_tracked_python.py")
TRACKED_PYTHON_LOADER = importlib.machinery.SourceFileLoader(
    "run_tracked_python_source", str(TRACKED_PYTHON_SOURCE)
)
TRACKED_PYTHON_SPEC = importlib.util.spec_from_loader(
    TRACKED_PYTHON_LOADER.name, TRACKED_PYTHON_LOADER
)
if TRACKED_PYTHON_SPEC is None:
    raise RuntimeError(f"cannot load tracked Python runner: {TRACKED_PYTHON_SOURCE}")
tracked_python = importlib.util.module_from_spec(TRACKED_PYTHON_SPEC)
sys.modules[TRACKED_PYTHON_SPEC.name] = tracked_python
TRACKED_PYTHON_LOADER.exec_module(tracked_python)

PATH_BOUNDARY_ADAPTER_SOURCE = SOURCE.with_name(
    "run_path_boundary_coverage_adapter.py.source"
)
PATH_BOUNDARY_ADAPTER_LOADER = importlib.machinery.SourceFileLoader(
    "path_boundary_coverage_adapter_source", str(PATH_BOUNDARY_ADAPTER_SOURCE)
)
PATH_BOUNDARY_ADAPTER_SPEC = importlib.util.spec_from_loader(
    PATH_BOUNDARY_ADAPTER_LOADER.name, PATH_BOUNDARY_ADAPTER_LOADER
)
if PATH_BOUNDARY_ADAPTER_SPEC is None:
    raise RuntimeError(
        f"cannot load path-boundary coverage adapter: {PATH_BOUNDARY_ADAPTER_SOURCE}"
    )
path_boundary_coverage_adapter = importlib.util.module_from_spec(
    PATH_BOUNDARY_ADAPTER_SPEC
)
sys.modules[PATH_BOUNDARY_ADAPTER_SPEC.name] = path_boundary_coverage_adapter
PATH_BOUNDARY_ADAPTER_LOADER.exec_module(path_boundary_coverage_adapter)

SHELL_ADAPTER_SOURCE = Path(__file__).resolve().with_name(
    "validate_skills_shell_adapter.py.source"
)
SHELL_ADAPTER_LOADER = importlib.machinery.SourceFileLoader(
    "validate_skills_shell_adapter_source", str(SHELL_ADAPTER_SOURCE)
)
SHELL_ADAPTER_SPEC = importlib.util.spec_from_loader(
    SHELL_ADAPTER_LOADER.name, SHELL_ADAPTER_LOADER
)
if SHELL_ADAPTER_SPEC is None:
    raise RuntimeError(f"cannot load shell adapter source: {SHELL_ADAPTER_SOURCE}")
shell_adapter = importlib.util.module_from_spec(SHELL_ADAPTER_SPEC)
sys.modules[SHELL_ADAPTER_SPEC.name] = shell_adapter
SHELL_ADAPTER_LOADER.exec_module(shell_adapter)

WORKFLOW_RUNTIME_SOURCE = Path(__file__).resolve().with_name(
    "run_workflow_runtime_selftest.py.source"
)
WORKFLOW_RUNTIME_LOADER = importlib.machinery.SourceFileLoader(
    "workflow_runtime_selftest_source", str(WORKFLOW_RUNTIME_SOURCE)
)
WORKFLOW_RUNTIME_SPEC = importlib.util.spec_from_loader(
    WORKFLOW_RUNTIME_LOADER.name, WORKFLOW_RUNTIME_LOADER
)
if WORKFLOW_RUNTIME_SPEC is None:
    raise RuntimeError(
        f"cannot load workflow Runtime source entry: {WORKFLOW_RUNTIME_SOURCE}"
    )
workflow_runtime_source = importlib.util.module_from_spec(WORKFLOW_RUNTIME_SPEC)
sys.modules[WORKFLOW_RUNTIME_SPEC.name] = workflow_runtime_source
WORKFLOW_RUNTIME_LOADER.exec_module(workflow_runtime_source)

DECISION_GRAPH_SELFTEST = Path(__file__).resolve().with_name(
    "run_decision_graph_selftest.py"
)
DECISION_GRAPH_LOADER = importlib.machinery.SourceFileLoader(
    "decision_graph_selftest_source", str(DECISION_GRAPH_SELFTEST)
)
DECISION_GRAPH_SPEC = importlib.util.spec_from_loader(
    DECISION_GRAPH_LOADER.name, DECISION_GRAPH_LOADER
)
if DECISION_GRAPH_SPEC is None:
    raise RuntimeError(
        f"cannot load Decision Graph selftest: {DECISION_GRAPH_SELFTEST}"
    )
decision_graph_selftest = importlib.util.module_from_spec(DECISION_GRAPH_SPEC)
sys.modules[DECISION_GRAPH_SPEC.name] = decision_graph_selftest
DECISION_GRAPH_LOADER.exec_module(decision_graph_selftest)

TASK_CONTEXT_SOURCE = Path(__file__).resolve().with_name(
    "run_task_context_selftest.py.source"
)
TASK_CONTEXT_LOADER = importlib.machinery.SourceFileLoader(
    "task_context_selftest_source", str(TASK_CONTEXT_SOURCE)
)
TASK_CONTEXT_SPEC = importlib.util.spec_from_loader(
    TASK_CONTEXT_LOADER.name, TASK_CONTEXT_LOADER
)
if TASK_CONTEXT_SPEC is None:
    raise RuntimeError(
        f"cannot load Task Context source entry: {TASK_CONTEXT_SOURCE}"
    )
task_context_source = importlib.util.module_from_spec(TASK_CONTEXT_SPEC)
sys.modules[TASK_CONTEXT_SPEC.name] = task_context_source
TASK_CONTEXT_LOADER.exec_module(task_context_source)


def main() -> int:
    problems: list[str] = []

    try:
        normalize_check_spec(
            CheckSpec("invalid-resource", [sys.executable, "-c", "pass"], resource_class=("unknown",))
        )
    except ValueError:
        pass
    else:
        problems.append("CheckSpec must reject unknown resource_class values")

    try:
        normalize_check_spec(
            CheckSpec(
                "invalid-platform",
                [sys.executable, "-c", "pass"],
                platforms=("plan9",),
            )
        )
    except ValueError:
        pass
    else:
        problems.append("CheckSpec must reject unknown platform values")

    try:
        normalize_check_spec(
            CheckSpec(
                "invalid-warning-policy",
                [sys.executable, "-c", "pass"],
                warning_policy="ignore",
            )
        )
    except ValueError:
        pass
    else:
        problems.append("CheckSpec must reject unknown warning_policy values")

    platform_command = PlatformCommand(
        windows=("powershell", "fixture.ps1"),
        linux=("bash", "fixture.sh"),
        macos=("bash", "fixture.sh"),
    )
    platform_spec = normalize_check_spec(CheckSpec("platform-command", platform_command))
    expected_platform_commands = {
        "windows": ["powershell", "fixture.ps1"],
        "linux": ["bash", "fixture.sh"],
        "macos": ["bash", "fixture.sh"],
    }
    for platform_name, expected_command in expected_platform_commands.items():
        if run_all_checks.resolve_check_command(platform_spec, platform_name) != expected_command:
            problems.append(f"platform adapter resolved the wrong {platform_name} command")

    quick_check_specs = [
        normalize_check_spec(check) for check in run_all_checks.quick_checks()
    ]
    quick_check_names = {check.name for check in quick_check_specs}
    quick_checks_by_name = {check.name: check for check in quick_check_specs}
    required_smoke_checks = {
        "policy-decision-engine-selftest",
        "test-oracle-contract-selftest",
        "internal-module-routing-selftest",
        "strong-model-wizard-residual-selftest",
        "git-policy-scope-selftest",
        "internal-module-route-scope-selftest",
        "parallelism-activation-selftest",
    }
    missing_smoke_checks = sorted(required_smoke_checks - quick_check_names)
    if missing_smoke_checks:
        problems.append(
            "Quick plan must keep runtime, boundary, oracle, registry, and residual smoke checks: "
            + ", ".join(missing_smoke_checks)
        )

    full_check_specs = [
        normalize_check_spec(check)
        for check in run_all_checks.default_checks_raw(
            include_composite_audit=False,
            include_current_install=False,
        )
    ]
    full_check_names = {check.name for check in full_check_specs}
    full_checks_by_name = {check.name: check for check in full_check_specs}
    validate_skills_check = full_checks_by_name.get("validate-skills")
    expected_validate_command = [
        sys.executable,
        "scripts/validate_skills_shell_adapter.py.source",
        "--json",
    ]
    if validate_skills_check is None:
        problems.append("Full plan lost validate-skills")
    elif validate_skills_check.command != expected_validate_command:
        problems.append("Full plan must execute the source-owned validate-skills shell adapter")
    elif validate_skills_check.warning_policy != "diagnostic":
        problems.append(
            "validate-skills structured optional coverage must remain diagnostic"
        )
    if not SHELL_ADAPTER_SOURCE.is_file():
        problems.append("validate-skills shell adapter source is missing")

    existing_bash = shell_adapter.discover_posix_shell(
        {"PATH": "fixture-path"},
        platform_name="win32",
        which=lambda command, **_: "X:/tools/bash.exe" if command == "bash" else None,
        is_file=lambda _: False,
    )
    if existing_bash != Path("X:/tools/bash.exe"):
        problems.append("validate-skills shell adapter must prefer Bash already on PATH")
    git_bash = Path("C:/Program Files/Git/bin/bash.exe")
    discovered_git_bash = shell_adapter.discover_posix_shell(
        {"PATH": "fixture-path", "ProgramFiles": "C:/Program Files"},
        platform_name="win32",
        which=lambda command, **_: (
            "C:/Program Files/Git/cmd/git.exe" if command == "git" else None
        ),
        is_file=lambda path: path == git_bash,
    )
    if discovered_git_bash != git_bash:
        problems.append("validate-skills shell adapter did not discover deterministic Git Bash")
    utf8_environment, selected_shell = shell_adapter.child_environment(
        {"PATH": "fixture-path", "ProgramFiles": "C:/Program Files"},
        platform_name="win32",
    )
    if Path("C:/Program Files/Git/bin/bash.exe").is_file():
        if selected_shell != git_bash:
            problems.append("validate-skills shell adapter did not select installed Git Bash")
        if utf8_environment.get("PATH", "").split(";")[0] != str(git_bash.parent):
            problems.append("validate-skills shell adapter did not prepend the Git Bash directory")
    if utf8_environment.get("PYTHONUTF8") != "1" or utf8_environment.get("PYTHONIOENCODING") != "utf-8":
        problems.append("validate-skills shell adapter did not enforce UTF-8 child I/O")
    source_owned_selftests = {
        "autonomy-pressure-selftest": "scripts/run_autonomy_pressure_selftest.py.source",
        "internal-module-routing-selftest": "scripts/run_internal_module_routing_selftest.py.source",
        "path-boundary-selftest": "scripts/run_path_boundary_coverage_adapter.py.source",
        "task-init-selftest": (
            "wuyong-task-wizard/internal-modules/wuyong-task-init/"
            "selftests/test_task_init.py.source"
        ),
        "skill-capability-selftest": "scripts/run_skill_capability_selftest.py.source",
        "skill-map-consistency-selftest": "scripts/run_skill_map_consistency_selftest.py.source",
        "route-engine-selftest": "scripts/run_route_engine_selftest.py.source",
        "routing-consistency-selftest": "scripts/run_routing_consistency_selftest.py.source",
        "runtime-execution-selftest": "scripts/run_runtime_execution_selftest.py.source",
        "task-context-selftest": "scripts/run_task_context_selftest.py.source",
        "workflow-runtime-selftest": "scripts/run_workflow_runtime_selftest.py.source",
    }
    for check_name, source_path in source_owned_selftests.items():
        check = full_checks_by_name.get(check_name)
        if check is None:
            problems.append(f"Full plan lost source-owned selftest {check_name}")
            continue
        expected_command = [sys.executable, source_path]
        if check.command != expected_command:
            problems.append(
                f"Full plan must execute canonical source for {check_name}: {source_path}"
            )
        if not (run_all_checks.ROOT / source_path).is_file():
            problems.append(f"Full plan source-owned selftest is missing: {source_path}")

    schema_projection_command = [
        sys.executable,
        "-m",
        "unittest",
        "wuyong-workflow-runtime/selftests/test_runtime_schema_projection.py",
    ]
    expected_schema_projection_command = [
        sys.executable,
        "wuyong-workflow-runtime/selftests/test_runtime_schema_projection.py.source",
    ]
    if (
        workflow_runtime_source.canonical_child_command(schema_projection_command)
        != expected_schema_projection_command
    ):
        problems.append(
            "workflow Runtime source entry must select a canonical unittest source sibling"
        )

    direct_source_command = [sys.executable, "test/test_autonomous_loop_runtime.py"]
    expected_direct_source_command = [
        sys.executable,
        "test/test_autonomous_loop_runtime.py.source",
    ]
    if (
        workflow_runtime_source.canonical_child_command(direct_source_command)
        != expected_direct_source_command
    ):
        problems.append(
            "workflow Runtime source entry must select a canonical direct source sibling"
        )

    protected_only_command = [
        sys.executable,
        "wuyong-workflow-runtime/scripts/workflow_orchestrator_contract_selftest.py",
    ]
    expected_protected_adapter_command = [
        sys.executable,
        "wuyong-workflow-runtime/scripts/workflow_runtime_source_compat_adapter.py.source",
        "--suite",
        "orchestrator",
    ]
    if (
        workflow_runtime_source.canonical_child_command(protected_only_command)
        != expected_protected_adapter_command
    ):
        problems.append(
            "workflow Runtime source entry must route the stale protected orchestrator fixture through the pinned compatibility adapter"
        )

    compatibility_commands = {
        "bridge": [sys.executable, "test/test_autonomous_workflow_bridge.py"],
        "host-runner": [
            sys.executable,
            "-m",
            "unittest",
            "wuyong-workflow-runtime/selftests/test_host_runner_contracts.py",
        ],
        "orchestrator": protected_only_command,
    }
    for suite, command in compatibility_commands.items():
        expected = [
            sys.executable,
            "wuyong-workflow-runtime/scripts/workflow_runtime_source_compat_adapter.py.source",
            "--suite",
            suite,
        ]
        if workflow_runtime_source.canonical_child_command(command) != expected:
            problems.append(
                f"workflow Runtime source entry compatibility mapping drifted: {suite}"
            )
    with mock.patch.object(
        workflow_runtime_source, "COMPAT_ADAPTER_SHA256", "0" * 64
    ):
        try:
            workflow_runtime_source.canonical_child_command(protected_only_command)
        except RuntimeError as exc:
            if "adapter bytes drifted" not in str(exc):
                problems.append(
                    "workflow Runtime source entry reported the wrong adapter drift reason"
                )
        else:
            problems.append(
                "workflow Runtime source entry must fail closed when the compatibility adapter drifts"
            )

    with tempfile.TemporaryDirectory(prefix="workflow-source-eligibility-") as raw_root:
        fixture_root = Path(raw_root)
        fixture_repo = fixture_root / "repo"
        fixture_repo.mkdir()

        def fixture_git(*args: str) -> None:
            completed = subprocess.run(
                ["git", *args],
                cwd=fixture_repo,
                check=False,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
            )
            if completed.returncode != 0:
                raise RuntimeError(
                    f"fixture git command failed: {' '.join(args)}\n{completed.stderr}"
                )

        fixture_git("init", "--quiet")
        fixture_git("config", "user.name", "Workflow Runtime Selftest")
        fixture_git("config", "user.email", "runtime-selftest@example.invalid")
        host_relative = Path(
            "wuyong-workflow-runtime/selftests/test_host_runner_contracts.py"
        )
        host_file = fixture_repo / host_relative
        host_file.parent.mkdir(parents=True)
        host_file.write_text("# protected fixture\n", encoding="utf-8")
        fixture_git("add", host_relative.as_posix())
        fixture_git("commit", "--quiet", "-m", "protected fixture")

        host_command = [sys.executable, "-m", "unittest", host_relative.as_posix()]
        host_source = Path(str(host_file) + ".source")
        host_source.write_text("raise SystemExit(0)\n", encoding="utf-8")
        if (
            workflow_runtime_source.canonical_child_command(
                host_command, root=fixture_repo
            )
            != host_command
        ):
            problems.append(
                "workflow Runtime source entry must reject an untracked Host runner shadow"
            )
        fixture_git(
            "add", Path(str(host_relative) + ".source").as_posix()
        )
        if (
            workflow_runtime_source.canonical_child_command(
                host_command, root=fixture_repo
            )
            != host_command
        ):
            problems.append(
                "workflow Runtime source entry must reject an index-only Host runner shadow"
            )

        fixture_git("commit", "--quiet", "-m", "canonical source fixture")
        expected_host_source = [
            sys.executable,
            Path(str(host_relative) + ".source").as_posix(),
        ]
        if (
            workflow_runtime_source.canonical_child_command(
                host_command, root=fixture_repo
            )
            != expected_host_source
        ):
            problems.append(
                "workflow Runtime source entry did not select a HEAD-tracked canonical source"
            )

        outside_source = fixture_root / "outside.py.source"
        outside_source.write_text("raise SystemExit(0)\n", encoding="utf-8")
        absolute_outside_command = [
            sys.executable,
            str(fixture_root / "outside.py"),
        ]
        if (
            workflow_runtime_source.canonical_child_command(
                absolute_outside_command, root=fixture_repo
            )
            != absolute_outside_command
        ):
            problems.append(
                "workflow Runtime source entry must reject an absolute source outside ROOT"
            )
        relative_outside_command = [sys.executable, "../outside.py"]
        if (
            workflow_runtime_source.canonical_child_command(
                relative_outside_command, root=fixture_repo
            )
            != relative_outside_command
        ):
            problems.append(
                "workflow Runtime source entry must reject a parent-relative source outside ROOT"
            )

        try:
            host_source.unlink()
            internal_symlink_target = fixture_repo / "internal-source-target.txt"
            internal_symlink_target.write_text(
                "raise SystemExit(0)\n", encoding="utf-8"
            )
            host_source.symlink_to(internal_symlink_target)
        except OSError:
            pass
        else:
            if (
                workflow_runtime_source.canonical_child_command(
                    host_command, root=fixture_repo
                )
                != host_command
            ):
                problems.append(
                    "workflow Runtime source entry must reject a symlinked canonical source"
                )

    reparse_attribute = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    reparse_stat = SimpleNamespace(
        st_mode=stat.S_IFREG,
        st_file_attributes=reparse_attribute,
    )
    if not workflow_runtime_source._is_link_or_reparse(reparse_stat):
        problems.append(
            "workflow Runtime source entry must recognize a Windows reparse point"
        )

    ambiguous_python_command = [sys.executable, "first.py", "second.py"]
    try:
        workflow_runtime_source.canonical_child_command(ambiguous_python_command)
    except RuntimeError:
        pass
    else:
        problems.append(
            "workflow Runtime source entry must reject a command with multiple Python files"
        )
    extra_argument_command = direct_source_command + ["--fixture-option"]
    try:
        workflow_runtime_source.canonical_child_command(extra_argument_command)
    except RuntimeError:
        pass
    else:
        problems.append(
            "workflow Runtime source entry must reject extra direct-script arguments"
        )
    extra_unittest_argument_command = [
        sys.executable,
        "-m",
        "unittest",
        "-v",
        "wuyong-workflow-runtime/selftests/test_runtime_schema_projection.py",
    ]
    try:
        workflow_runtime_source.canonical_child_command(
            extra_unittest_argument_command
        )
    except RuntimeError:
        pass
    else:
        problems.append(
            "workflow Runtime source entry must reject extra unittest arguments"
        )

    class DecisionGraphCoverageTest:
        def __init__(self, identifier: str) -> None:
            self.identifier = identifier

        def id(self) -> str:
            return self.identifier

    def decision_graph_result(
        skipped: list[tuple[str, str]], *, successful: bool = True
    ) -> SimpleNamespace:
        return SimpleNamespace(
            skipped=[
                (DecisionGraphCoverageTest(identifier), reason)
                for identifier, reason in skipped
            ],
            wasSuccessful=lambda: successful,
        )

    decision_graph_optional_skip = [
        (
            decision_graph_selftest.WINDOWS_CASE_ALIAS_TEST,
            "Windows case-alias CAS regression",
        )
    ]
    posix_decision_coverage = decision_graph_selftest.platform_coverage_result(
        decision_graph_result(decision_graph_optional_skip), "posix"
    )
    if (
        posix_decision_coverage.get("coverage_complete") is not False
        or posix_decision_coverage.get("required_checks_complete") is not True
        or posix_decision_coverage.get("skipped_checks")
        != [decision_graph_selftest.WINDOWS_CASE_ALIAS_CHECK]
    ):
        problems.append(
            "Decision Graph selftest lost structured POSIX optional coverage"
        )
    windows_decision_coverage = decision_graph_selftest.platform_coverage_result(
        decision_graph_result([]), "nt"
    )
    if (
        windows_decision_coverage.get("coverage_complete") is not True
        or windows_decision_coverage.get("required_checks_complete") is not True
        or windows_decision_coverage.get("skipped_checks") != []
    ):
        problems.append(
            "Decision Graph selftest did not recognize complete Windows coverage"
        )
    windows_optional_coverage = decision_graph_selftest.platform_coverage_result(
        decision_graph_result(
            [
                (
                    decision_graph_selftest.WINDOWS_CASE_ALIAS_TEST,
                    "temporary root has no drive-letter case alias",
                )
            ]
        ),
        "nt",
    )
    if (
        windows_optional_coverage.get("coverage_complete") is not False
        or windows_optional_coverage.get("required_checks_complete") is not True
    ):
        problems.append(
            "Decision Graph selftest lost bounded Windows environment optionality"
        )
    for bad_result, platform_name in (
        (decision_graph_result([]), "posix"),
        (
            decision_graph_result(
                [("unexpected.DecisionGraphTest.test_skip", "unexpected")]
            ),
            "posix",
        ),
        (
            decision_graph_result(
                [
                    (
                        decision_graph_selftest.WINDOWS_CASE_ALIAS_TEST,
                        "unknown Windows skip reason",
                    )
                ]
            ),
            "nt",
        ),
    ):
        try:
            decision_graph_selftest.platform_coverage_result(
                bad_result, platform_name
            )
        except RuntimeError:
            pass
        else:
            problems.append(
                "Decision Graph selftest accepted unbound nested skip coverage"
            )
    child_coverage, child_problems = run_all_checks.structured_child_coverage(
        json.dumps({"status": "pass", **posix_decision_coverage}), ""
    )
    if (
        child_problems
        or child_coverage.get("required_checks_complete") is not True
        or child_coverage.get("coverage_complete") is not False
        or child_coverage.get("skipped_checks")
        != [decision_graph_selftest.WINDOWS_CASE_ALIAS_CHECK]
    ):
        problems.append(
            "healthcheck did not accept Decision Graph structured optional coverage"
        )

    expected_workflow_platform_skips = {
        "win32": ["bounded-recovery-posix-executable-path-contract"],
        "linux": [
            "bounded-recovery-windows-executable-path-contract",
            "host-runner-windows-fixed-taskkill-path-contract",
        ],
        "darwin": [
            "bounded-recovery-windows-executable-path-contract",
            "host-runner-windows-fixed-taskkill-path-contract",
        ],
    }

    def workflow_skip_observation(platform_name: str) -> list[dict[str, object]]:
        observed = [
            {
                "label": "bounded recovery deterministic runtime",
                "returncode": 0,
                "stdout_tail": [],
                "stderr_tail": ["OK (skipped=1)"],
            }
        ]
        if platform_name in {"linux", "darwin"}:
            observed.append(
                {
                    "label": "bounded recovery Host runner contracts",
                    "returncode": 0,
                    "stdout_tail": [],
                    "stderr_tail": ["OK (skipped=1)"],
                }
            )
        return observed

    for platform_name, expected_skips in expected_workflow_platform_skips.items():
        coverage_result = workflow_runtime_source.platform_coverage_result(
            workflow_skip_observation(platform_name), platform_name
        )
        if (
            coverage_result.get("status") != "PASS"
            or coverage_result.get("skipped") != len(expected_skips)
            or coverage_result.get("skipped_checks") != expected_skips
            or coverage_result.get("coverage_complete") is not False
            or coverage_result.get("required_checks_complete") is not True
        ):
            problems.append(
                f"workflow Runtime source entry lost optional platform coverage: {platform_name}"
            )
    try:
        workflow_runtime_source.platform_coverage_result(
            workflow_skip_observation("win32"), "unsupported-fixture"
        )
    except RuntimeError:
        pass
    else:
        problems.append(
            "workflow Runtime source entry must reject an unsupported coverage platform"
        )
    unexpected_workflow_skip = [
        *workflow_skip_observation("win32"),
        {
            "label": "workflow admission contracts",
            "returncode": 0,
            "stdout_tail": [],
            "stderr_tail": ["OK (skipped=1)"],
        },
    ]
    for drifted_observation in ([], unexpected_workflow_skip):
        try:
            workflow_runtime_source.platform_coverage_result(
                drifted_observation, "win32"
            )
        except RuntimeError:
            pass
        else:
            problems.append(
                "workflow Runtime source entry must fail closed on unknown nested skip coverage"
            )

    current_workflow_skip_observation = workflow_skip_observation(sys.platform)

    original_aggregate = workflow_runtime_source._load_aggregator()
    original_aggregate_calls: list[tuple[str, list[str]]] = []

    def capture_original_aggregate(
        label: str, args: list[str]
    ) -> dict[str, object]:
        original_aggregate_calls.append((label, list(args)))
        return {"label": label, "returncode": 0}

    original_aggregate.run = capture_original_aggregate
    with redirect_stdout(io.StringIO()):
        original_aggregate_result = int(original_aggregate.main())
    canonical_aggregate = workflow_runtime_source._load_aggregator()
    canonical_aggregate_calls: list[tuple[str, list[str]]] = []

    def capture_canonical_aggregate(
        label: str, args: list[str]
    ) -> dict[str, object]:
        canonical_aggregate_calls.append((label, list(args)))
        return {"label": label, "returncode": 0}

    canonical_aggregate.run = capture_canonical_aggregate
    with redirect_stdout(io.StringIO()):
        canonical_aggregate_result = workflow_runtime_source.run_canonical_aggregate(
            canonical_aggregate
        )
    expected_aggregate_calls = [
        (
            label,
            workflow_runtime_source.canonical_child_command(command),
        )
        for label, command in original_aggregate_calls
    ]
    if not original_aggregate_calls:
        problems.append("workflow Runtime aggregate must retain required child calls")
    if canonical_aggregate_calls != expected_aggregate_calls:
        problems.append(
            "workflow Runtime source entry changed aggregate child order or arguments"
        )
    if canonical_aggregate_result != original_aggregate_result:
        problems.append("workflow Runtime source entry changed aggregate result code")
    if canonical_aggregate.run is not capture_canonical_aggregate:
        problems.append(
            "workflow Runtime source entry did not restore the aggregate runner after success"
        )

    propagated_calls: list[tuple[str, list[str]]] = []

    def propagated_failure(label: str, args: list[str]) -> dict[str, object]:
        propagated_calls.append((label, args))
        raise RuntimeError("synthetic workflow Runtime child failure")

    failure_module = SimpleNamespace(run=propagated_failure)

    def invoke_failure() -> int:
        return failure_module.run("synthetic", direct_source_command)

    failure_module.main = invoke_failure
    try:
        workflow_runtime_source.run_canonical_aggregate(failure_module)
    except RuntimeError as exc:
        if str(exc) != "synthetic workflow Runtime child failure":
            problems.append("workflow Runtime source entry changed the child failure")
    else:
        problems.append("workflow Runtime source entry swallowed a required child failure")
    if propagated_calls != [("synthetic", expected_direct_source_command)]:
        problems.append(
            "workflow Runtime source entry did not bind failure propagation to the source child"
        )
    if failure_module.run is not propagated_failure:
        problems.append("workflow Runtime source entry did not restore the aggregate runner")

    environment_keys = ("TMPDIR", "TEMP", "TMP")
    outer_environment = {key: os.environ.get(key) for key in environment_keys}
    original_loader = workflow_runtime_source._load_aggregator
    original_runner = workflow_runtime_source.run_canonical_aggregate
    environment_fixture_root = tempfile.gettempdir()
    try:
        os.environ["TMPDIR"] = environment_fixture_root
        os.environ.pop("TEMP", None)
        os.environ["TMP"] = environment_fixture_root
        expected_environment = {
            key: os.environ.get(key) for key in environment_keys
        }
        observed_temporary_environments: list[dict[str, str | None]] = []
        observed_temp_directories_exist: list[bool] = []
        workflow_runtime_source._load_aggregator = lambda: SimpleNamespace()

        def successful_environment_runner(
            _module: object,
            *,
            observed_checks: list[dict[str, object]] | None = None,
        ) -> int:
            observed = {key: os.environ.get(key) for key in environment_keys}
            observed_temporary_environments.append(observed)
            values = list(observed.values())
            observed_temp_directories_exist.append(
                bool(values and values[0] and Path(values[0]).is_dir())
            )
            if observed_checks is not None:
                observed_checks.extend(current_workflow_skip_observation)
            return 0

        workflow_runtime_source.run_canonical_aggregate = (
            successful_environment_runner
        )
        workflow_success_output = io.StringIO()
        with redirect_stdout(workflow_success_output):
            environment_success = workflow_runtime_source.main()
        if environment_success != 0:
            problems.append(
                "workflow Runtime source entry changed a successful aggregate result"
            )
        workflow_child_coverage, workflow_contract_problems = (
            run_all_checks.structured_child_coverage(
                workflow_success_output.getvalue(), ""
            )
        )
        if workflow_contract_problems:
            problems.append(
                "workflow Runtime source entry emitted an invalid child coverage contract"
            )
        if (
            run_all_checks.classify_skip_output(
                workflow_success_output.getvalue(), "", returncode=0
            )
            != (False, len(current_workflow_skip_observation), False)
            or workflow_child_coverage.get("coverage_complete") is not False
            or workflow_child_coverage.get("required_checks_complete") is not True
            or workflow_child_coverage.get("skipped_checks")
            != workflow_runtime_source.platform_coverage_result(
                current_workflow_skip_observation
            )["skipped_checks"]
        ):
            problems.append(
                "workflow Runtime source entry did not expose its optional native-platform skip"
            )
        if {key: os.environ.get(key) for key in environment_keys} != expected_environment:
            problems.append(
                "workflow Runtime source entry did not restore the environment after success"
            )
        observed_environment = (
            observed_temporary_environments[0]
            if observed_temporary_environments
            else {}
        )
        observed_temp_values = list(observed_environment.values())
        if (
            not observed_temp_values
            or any(value is None for value in observed_temp_values)
            or len(set(observed_temp_values)) != 1
            or not observed_temp_directories_exist
            or not observed_temp_directories_exist[0]
        ):
            problems.append(
                "workflow Runtime source entry did not bind all temp variables to one test root"
            )

        def failing_environment_runner(
            _module: object,
            *,
            observed_checks: list[dict[str, object]] | None = None,
        ) -> int:
            raise RuntimeError("synthetic aggregate failure")

        workflow_runtime_source.run_canonical_aggregate = failing_environment_runner
        try:
            workflow_runtime_source.main()
        except RuntimeError as exc:
            if str(exc) != "synthetic aggregate failure":
                problems.append(
                    "workflow Runtime source entry changed an aggregate exception"
                )
        else:
            problems.append(
                "workflow Runtime source entry swallowed an aggregate exception"
            )
        if {key: os.environ.get(key) for key in environment_keys} != expected_environment:
            problems.append(
                "workflow Runtime source entry did not restore the environment after failure"
            )
    finally:
        workflow_runtime_source._load_aggregator = original_loader
        workflow_runtime_source.run_canonical_aggregate = original_runner
        for key, value in outer_environment.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    capability_registry_check = full_checks_by_name.get("capability-registry-check")
    expected_capability_registry_command = [
        sys.executable,
        "scripts/build_skill_capability_registry_source_adapter.py.source",
        "--check",
    ]
    if capability_registry_check is None:
        problems.append("Full plan lost capability-registry-check")
    elif capability_registry_check.command != expected_capability_registry_command:
        problems.append(
            "Full plan must execute the canonical source capability Registry adapter"
        )

    sync_adapter = "scripts/sync_skill_capabilities_source_adapter.py.source"
    validator_adapter = (
        "scripts/validate_skill_capabilities_source_adapter.py.source"
    )
    for adapter in (sync_adapter, validator_adapter):
        if not (run_all_checks.ROOT / adapter).is_file():
            problems.append(f"canonical capability adapter is missing: {adapter}")
    expected_full_capability_commands = {
        "capability-validate": [sys.executable, validator_adapter],
        "capability-sync-check": [sys.executable, sync_adapter, "--check"],
        "capability-schema-validate": [
            sys.executable,
            validator_adapter,
            "--schema",
        ],
        "capability-sync-validate": [
            sys.executable,
            validator_adapter,
            "--sync",
        ],
    }
    for check_name, expected_command in expected_full_capability_commands.items():
        check = full_checks_by_name.get(check_name)
        if check is None:
            problems.append(f"Full plan lost {check_name}")
            continue
        if check.command != expected_command:
            problems.append(
                f"Full plan must execute the canonical capability adapter for {check_name}"
            )
        if check.required is not True:
            problems.append(f"{check_name} must remain a required CheckSpec")
    quick_capability_validate = quick_checks_by_name.get("capability-validate")
    if quick_capability_validate is None:
        problems.append("Quick plan lost capability-validate")
    else:
        if quick_capability_validate.command != [sys.executable, validator_adapter]:
            problems.append(
                "Quick plan must execute the canonical capability validator adapter"
            )
        if quick_capability_validate.required is not True:
            problems.append("Quick capability-validate must remain a required CheckSpec")

    for required_check_name in (
        "path-boundary-selftest",
        "task-init-selftest",
        "diagram-designer-selftest",
    ):
        required_check = full_checks_by_name.get(required_check_name)
        if required_check is None or required_check.required is not True:
            problems.append(
                f"{required_check_name} must remain a required CheckSpec"
            )

    optional_path_skips, unknown_path_skips = (
        path_boundary_coverage_adapter.classify_skip_lines(
            [
                "SKIP symlink escape test: [WinError 1314] "
                "Windows symlink privilege unavailable"
            ],
            "windows",
        )
    )
    if optional_path_skips != ["symlink-escape-test"] or unknown_path_skips:
        problems.append(
            "path-boundary adapter must accept only the exact Windows WinError 1314 skip"
        )
    for platform_name, skip_line in (
        (
            "windows",
            "SKIP symlink escape test: [WinError 5] access denied",
        ),
        (
            "posix",
            "SKIP symlink escape test: [WinError 1314] unexpected foreign output",
        ),
        ("windows", "SKIP required path-boundary assertion"),
        ("windows", "OK (skipped=1)"),
        ("windows", "test_required_boundary (...) ... skipped 'unexpected'"),
    ):
        _, unknown_path_skips = path_boundary_coverage_adapter.classify_skip_lines(
            [skip_line], platform_name
        )
        if unknown_path_skips != ["unclassified-required-skip"]:
            problems.append(
                "path-boundary adapter must keep unknown, non-Windows, and non-1314 skips required"
            )
    nested_source_wrappers = (
        (
            "runtime_execution_source_wrapper",
            "scripts/run_runtime_execution_selftest.py.source",
            "TEST",
            (
                "wuyong-task-wizard/internal-runtime/execution-adapter/"
                "selftests/runtime_execution_boundary_cases.py.source"
            ),
        ),
        (
            "task_context_source_wrapper",
            "scripts/run_task_context_selftest.py.source",
            "SNAPSHOT_TEST",
            "test/test_project_context_snapshot.py.source",
        ),
    )
    for module_name, wrapper_path, attribute, child_path in nested_source_wrappers:
        wrapper_loader = importlib.machinery.SourceFileLoader(
            module_name,
            str(run_all_checks.ROOT / wrapper_path),
        )
        wrapper_spec = importlib.util.spec_from_loader(wrapper_loader.name, wrapper_loader)
        if wrapper_spec is None:
            problems.append(f"Cannot load source wrapper: {wrapper_path}")
            continue
        wrapper_module = importlib.util.module_from_spec(wrapper_spec)
        sys.modules[wrapper_spec.name] = wrapper_module
        wrapper_loader.exec_module(wrapper_module)
        expected_child = run_all_checks.ROOT / child_path
        if getattr(wrapper_module, attribute, None) != expected_child:
            problems.append(
                f"Source wrapper must execute canonical child: {wrapper_path} -> {child_path}"
            )
    if "git-policy-scope-selftest" not in full_check_names:
        problems.append("Full plan must keep the Git policy scope contract")
    if "internal-module-route-scope-selftest" not in full_check_names:
        problems.append("Full plan must keep the internal-module route scope contract")
    moved_to_full = {
        "validate-skills",
        "wizard-scope-lock-selftest",
        "verification-gate-selftest",
        "workflow-runtime-selftest",
        "task-context-selftest",
        "task-resume-selftest",
        "autonomy-pressure-selftest",
    }
    missing_full = sorted(moved_to_full - full_check_names)
    if missing_full:
        problems.append("Full plan lost targeted runtime coverage: " + ", ".join(missing_full))
    leaked_quick = sorted(moved_to_full & quick_check_names)
    if leaked_quick:
        problems.append("Quick plan reruns targeted/full runtime suites: " + ", ".join(leaked_quick))
    regression_checks = {"runtime-perf-selftest", "runtime-complexity-guard"}
    if not regression_checks <= full_check_names:
        problems.append("Full plan lost runtime regression guards")
    verification_gate_checks = [
        normalize_check_spec(check)
        for check in run_all_checks.default_checks_raw(
            include_composite_audit=True,
            include_current_install=False,
        )
        if normalize_check_spec(check).name == "verification-gate-selftest"
    ]
    if len(verification_gate_checks) != 1:
        problems.append("Default/full plan must contain exactly one verification-gate-selftest")
    elif verification_gate_checks[0].parallel_safe:
        problems.append("verification-gate-selftest must run outside parallel segments")
    elif "git_repo" not in verification_gate_checks[0].resource_class:
        problems.append("verification-gate-selftest must declare its git_repo resource")
    planned = [
        ("tuple-ok", [sys.executable, "-c", "print('tuple ok')"]),
        CheckSpec("spec-ok", [sys.executable, "-c", "print('spec ok')"], timeout_seconds=5),
    ]
    results = run_named_checks(planned, timeout_seconds=5, workers=2)
    if [item["name"] for item in results] != ["tuple-ok", "spec-ok"]:
        problems.append("run_named_checks must preserve planned check order")
    if any(item["status"] != "PASS" for item in results):
        problems.append("tuple and CheckSpec commands should pass")

    override = run_named_checks(
        [
            CheckSpec(
                "timeout-override",
                [sys.executable, "-c", "import time; time.sleep(0.05); print('override ok')"],
                timeout_seconds=5,
            )
        ],
        timeout_seconds=0.001,
        workers=1,
    )
    if override[0]["status"] != "PASS":
        problems.append("CheckSpec timeout_seconds should override global timeout")

    serial = run_named_checks(
        [
            CheckSpec("serial-a", [sys.executable, "-c", "print('a')"], parallel_safe=False),
            CheckSpec("serial-b", [sys.executable, "-c", "print('b')"]),
        ],
        timeout_seconds=5,
        workers=2,
    )
    if [item["name"] for item in serial] != ["serial-a", "serial-b"] or any(item["status"] != "PASS" for item in serial):
        problems.append("parallel_safe=False should still run checks sequentially and preserve order")

    before_verification_done = threading.Event()
    verification_done = threading.Event()
    barrier_violations: list[str] = []
    original_run_subprocess = run_all_checks.run_subprocess

    def barrier_run_subprocess(name, command, env=None, timeout_seconds=5):
        del command, env, timeout_seconds
        if name == "parallel-before-verification":
            time.sleep(0.05)
            before_verification_done.set()
        elif name == "verification-gate-selftest":
            if not before_verification_done.is_set():
                barrier_violations.append("verification gate started before the preceding parallel segment completed")
            verification_done.set()
        elif name == "parallel-after-verification" and not verification_done.is_set():
            barrier_violations.append("following parallel segment started before the verification gate completed")
        return {
            "name": name,
            "command": name,
            "status": "PASS",
            "returncode": 0,
            "stdout_tail": "",
            "stderr_tail": "",
        }

    try:
        run_all_checks.run_subprocess = barrier_run_subprocess
        barrier_results = run_named_checks(
            [
                CheckSpec("parallel-before-verification", [sys.executable, "-c", "pass"]),
                CheckSpec(
                    "verification-gate-selftest",
                    [sys.executable, "-c", "pass"],
                    parallel_safe=False,
                ),
                CheckSpec("parallel-after-verification", [sys.executable, "-c", "pass"]),
            ],
            timeout_seconds=5,
            workers=3,
        )
    finally:
        run_all_checks.run_subprocess = original_run_subprocess
    if barrier_violations or any(item["status"] != "PASS" for item in barrier_results):
        problems.append(
            "verification-gate-selftest scheduling barrier failed: "
            + "; ".join(barrier_violations or ["synthetic barrier check did not pass"])
        )

    active_resources: set[str] = set()
    resource_conflicts: list[str] = []

    def resource_run_subprocess(name, command, env=None, timeout_seconds=5):
        del command, env, timeout_seconds
        resource = "git_repo" if name.startswith("git-") else "process_registry"
        if resource in active_resources:
            resource_conflicts.append(resource)
        active_resources.add(resource)
        time.sleep(0.03)
        active_resources.remove(resource)
        return {
            "name": name, "command": name, "status": "PASS", "returncode": 0,
            "stdout_tail": "", "stderr_tail": "",
        }

    try:
        run_all_checks.run_subprocess = resource_run_subprocess
        resource_results = run_named_checks(
            [
                CheckSpec("git-a", [sys.executable, "-c", "pass"], resource_class=("git_repo",)),
                CheckSpec("git-b", [sys.executable, "-c", "pass"], resource_class=("git_repo",)),
                CheckSpec("process-a", [sys.executable, "-c", "pass"], resource_class=("process_registry",)),
            ],
            timeout_seconds=5,
            workers=3,
        )
    finally:
        run_all_checks.run_subprocess = original_run_subprocess
    if resource_conflicts or any(item["status"] != "PASS" for item in resource_results):
        problems.append("checks sharing an exclusive resource_class overlapped")

    composite_audits = [
        normalize_check_spec(check)
        for check in run_all_checks.default_checks_raw(
            include_composite_audit=True,
            include_current_install=False,
        )
        if normalize_check_spec(check).name == "audit-with-all-selftests"
    ]
    if len(composite_audits) != 1:
        problems.append("Full plan must contain exactly one audit-with-all-selftests composite check")
    else:
        composite_audit = composite_audits[0]
        if composite_audit.parallel_safe:
            problems.append("audit-with-all-selftests must run outside parallel segments")
        composite_command = composite_audit.command
        if not isinstance(composite_command, list):
            problems.append("audit-with-all-selftests command must use argv form")
        else:
            retired_flags = {
                "--include-task-wizard-supervisor-flag-selftest",
                "--include-task-wizard-supervisor-worker-mode-selftest",
            }
            leaked_flags = sorted(retired_flags & set(composite_command))
            if leaked_flags:
                problems.append(f"audit-with-all-selftests retains retired Supervisor flags: {leaked_flags}")

    filtered = [
        check
        for check in [
            CheckSpec("version-verify-current-install", [sys.executable, "-c", "print('skip')"], uses_global_codex_home=True),
            ("keep", [sys.executable, "-c", "print('keep')"]),
        ]
        if normalize_check_spec(check).name != "version-verify-current-install"
    ]
    if len(filtered) != 1 or normalize_check_spec(filtered[0]).name != "keep":
        problems.append("current-install filtering must work for CheckSpec and tuple checks")

    with tempfile.TemporaryDirectory(dir=run_all_checks.ROOT) as tmp:
        unittest_script = Path(tmp) / "synthetic_unittest_script.py"
        unittest_script.write_text(
            "\n".join(
                [
                    "import unittest",
                    "",
                    "class SyntheticTrackedPython(unittest.TestCase):",
                    "    def test_runs(self):",
                    "        self.assertTrue(True)",
                    "",
                    "if __name__ == '__main__':",
                    "    unittest.main(verbosity=2)",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        rel_unittest_script = unittest_script.relative_to(run_all_checks.ROOT).as_posix()
        tracked_unittest = run_named_checks(
            [
                CheckSpec(
                    "tracked-python-unittest",
                    [sys.executable, "-E", "-X", "utf8", "-B", rel_unittest_script],
                )
            ],
            timeout_seconds=5,
            workers=1,
        )[0]

        runner_path = str(run_all_checks.ROOT / "scripts" / "run_tracked_python.py")
        rewrite_cases = [
            [sys.executable, "-B", "-E", "-I", "-O", "-OO", "-X", "utf8", rel_unittest_script, "--flag"],
            ["python3", "-Xutf8", "-B", rel_unittest_script],
            ["py", "-3", "-X", "utf8", "-B", rel_unittest_script],
        ]
        for original in rewrite_cases:
            script_index = original.index(rel_unittest_script)
            expected = [
                *original[:script_index],
                runner_path,
                rel_unittest_script,
                *original[script_index + 1 :],
            ]
            healthcheck_rewritten = run_all_checks.command_with_tracked_python_runner(original)
            runner_rewritten = tracked_python._rewrite_python_command(original)
            if healthcheck_rewritten != expected:
                problems.append(f"healthcheck runner failed to parse Python options: {original}")
            if runner_rewritten != expected:
                problems.append(f"tracked runner failed to parse Python options: {original}")

        for original in (
            [sys.executable, "-B", "-c", "print('inline')"],
            ["py", "-3", "-X", "utf8", "-m", "unittest"],
        ):
            if run_all_checks.command_with_tracked_python_runner(original) != original:
                problems.append(f"healthcheck runner must not rewrite -c/-m commands: {original}")
            if tracked_python._rewrite_python_command(original) != original:
                problems.append(f"tracked runner must not rewrite -c/-m commands: {original}")

        syntax_error_script = Path(tmp) / "syntax_error.py"
        syntax_error_script.write_text("if True print('broken')\n", encoding="utf-8")
        syntax_error_pyc = Path(tmp) / "syntax_error.pyc"
        with mock.patch.object(
            tracked_python,
            "_git_blob_bytes",
            side_effect=AssertionError("ordinary syntax errors must not use Git fallback"),
        ):
            try:
                tracked_python._patched_py_compile(
                    str(syntax_error_script),
                    cfile=str(syntax_error_pyc),
                    doraise=True,
                )
            except py_compile.PyCompileError:
                pass
            else:
                problems.append("ordinary worktree syntax errors must fail without Git fallback")

        protected_script = Path(tmp) / "protected.py"
        protected_script.write_bytes(tracked_python.PROTECTED_PREFIX + b"\x00hidden")
        indexed_source = b"VALUE = 42\n"
        with mock.patch.object(
            tracked_python, "_git_blob_bytes", return_value=indexed_source
        ) as git_fallback:
            if tracked_python.tracked_source_bytes(protected_script) != indexed_source:
                problems.append("protected worktree bytes must use indexed source")
            if git_fallback.call_count != 1:
                problems.append("protected worktree bytes must perform one Git fallback")

        undecodable_script = Path(tmp) / "undecodable.py"
        undecodable_script.write_bytes(b"\xff\xfe")
        with mock.patch.object(
            tracked_python, "_git_blob_bytes", return_value=indexed_source
        ) as git_fallback:
            if tracked_python.tracked_source_bytes(undecodable_script) != indexed_source:
                problems.append("undecodable worktree bytes must use indexed source")
            if git_fallback.call_count != 1:
                problems.append("undecodable worktree bytes must perform one Git fallback")

        with tempfile.TemporaryDirectory() as compile_tmp:
            compiled_fallback = Path(compile_tmp) / "protected.pyc"
            source_stat = protected_script.stat()
            with mock.patch.object(
                tracked_python, "_git_blob_bytes", return_value=indexed_source
            ):
                result = tracked_python._patched_py_compile(
                    str(protected_script),
                    cfile=str(compiled_fallback),
                    doraise=True,
                    invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP,
                )
            if result != str(compiled_fallback) or not compiled_fallback.is_file():
                problems.append("protected py_compile fallback must materialize the requested pyc")
            else:
                bytecode = compiled_fallback.read_bytes()
                flags, source_mtime, source_size = struct.unpack("<III", bytecode[4:16])
                if flags != 0 or (source_mtime, source_size) != (
                    int(source_stat.st_mtime) & 0xFFFFFFFF,
                    source_stat.st_size & 0xFFFFFFFF,
                ):
                    problems.append(
                        "protected py_compile timestamp header must bind the requested source stat"
                    )
                namespace: dict[str, object] = {}
                exec(marshal.loads(bytecode[16:]), namespace)
                if namespace.get("VALUE") != 42:
                    problems.append("protected py_compile cfile must contain indexed source code")

            checked_hash_cfile = Path(compile_tmp) / "protected-checked-hash.pyc"
            with mock.patch.object(
                tracked_python, "_git_blob_bytes", return_value=indexed_source
            ):
                tracked_python._patched_py_compile(
                    str(protected_script),
                    cfile=str(checked_hash_cfile),
                    doraise=True,
                    invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH,
                )
            checked_hash_bytecode = checked_hash_cfile.read_bytes()
            checked_flags = struct.unpack("<I", checked_hash_bytecode[4:8])[0]
            if checked_flags != 3 or checked_hash_bytecode[8:16] != importlib.util.source_hash(
                indexed_source
            ):
                problems.append(
                    "protected py_compile checked-hash header must bind indexed source bytes"
                )

            unsupported_cfile = Path(compile_tmp) / "unsupported-runtime.pyc"
            with (
                mock.patch.object(
                    tracked_python, "_git_blob_bytes", return_value=indexed_source
                ),
                mock.patch.object(
                    tracked_python.importlib._bootstrap_external,
                    "_write_atomic",
                    None,
                ),
            ):
                try:
                    tracked_python._patched_py_compile(
                        str(protected_script),
                        cfile=str(unsupported_cfile),
                        doraise=True,
                    )
                except RuntimeError as exc:
                    if "cannot preserve" not in str(exc):
                        problems.append("unsupported protected py_compile failure must be explicit")
                else:
                    problems.append("unsupported protected py_compile runtime must fail closed")
            if unsupported_cfile.exists():
                problems.append("failed-closed protected py_compile must not create a cfile")

        with (
            mock.patch.object(tracked_python, "_git_blob_bytes", return_value=indexed_source),
            mock.patch.object(sys, "pycache_prefix", None),
        ):
            try:
                tracked_python._patched_py_compile(str(protected_script), doraise=True)
            except ValueError as exc:
                if "outside the repository" not in str(exc):
                    problems.append("protected py_compile repository cfile failure must be explicit")
            else:
                problems.append("protected py_compile must not create a default cfile in the repository")

        git_calls: list[list[str]] = []

        def indexed_git(command, **kwargs):
            del kwargs
            git_calls.append(command)
            return SimpleNamespace(returncode=0, stdout=indexed_source, stderr=b"")

        with mock.patch.object(tracked_python, "_ORIGINAL_RUN", side_effect=indexed_git):
            observed_source = tracked_python._git_blob_bytes(rel_unittest_script)
        if observed_source != indexed_source or git_calls != [
            [tracked_python.GIT_EXE, "cat-file", "blob", f":{rel_unittest_script}"]
        ]:
            problems.append("Git fallback must read the current index before any historical tree")

        missing_calls: list[list[str]] = []

        def missing_index(command, **kwargs):
            del kwargs
            missing_calls.append(command)
            return SimpleNamespace(returncode=128, stdout=b"", stderr=b"missing")

        with mock.patch.object(tracked_python, "_ORIGINAL_RUN", side_effect=missing_index):
            try:
                tracked_python._git_blob_bytes(rel_unittest_script)
            except FileNotFoundError:
                pass
            else:
                problems.append("missing index entries must not fall back to stale HEAD source")
        if len(missing_calls) != 1 or missing_calls[0][-1] != f":{rel_unittest_script}":
            problems.append("missing index entries must stop after the authoritative index lookup")
    if tracked_unittest.get("status") != "PASS":
        problems.append("run_tracked_python wrapper must execute unittest scripts successfully")
    if "Ran 1 test" not in tracked_unittest.get("stderr_tail", ""):
        problems.append("run_tracked_python wrapper must expose tests to unittest.main")

    platform_current_plans = {
        platform_name: [
            normalize_check_spec(check).name
            for check in run_all_checks.current_install_checks(platform_name)
        ]
        for platform_name in ("windows", "linux", "macos")
    }
    for platform_name in ("linux", "macos"):
        names = platform_current_plans[platform_name]
        if "codex-tui-keymap-current-install" in names:
            problems.append(
                f"{platform_name} current-install must not run the Windows Codex TUI keymap guard"
            )
        if "version-verify-current-install" not in names:
            problems.append(
                f"{platform_name} current-install must still verify installed skill versions"
            )
    if "codex-tui-keymap-current-install" not in platform_current_plans["windows"]:
        problems.append("Windows current-install must include the Codex TUI keymap guard")
    canonical_current = run_all_checks.current_install_check_specs()
    if len(run_all_checks.check_names(canonical_current)) != len(
        set(run_all_checks.check_names(canonical_current))
    ):
        problems.append("canonical current-install plan contains duplicate checks")
    for platform_name, names in platform_current_plans.items():
        if len(names) != len(set(names)):
            problems.append(f"{platform_name} projection contains duplicate checks")
    platform_full_plans = {
        platform_name: [
            run_all_checks.normalize_check_spec(check).name
            for check in run_all_checks.derive_platform_checks(
                run_all_checks.default_checks(
                    include_composite_audit=False,
                    include_current_install=False,
                ),
                platform_name,
            )
        ]
        for platform_name in ("windows", "linux", "macos")
    }
    for platform_name in ("linux", "macos"):
        if "install-scope-windows-selftest" in platform_full_plans[platform_name]:
            problems.append(
                f"{platform_name} full plan must not run the Windows install-scope selftest"
            )
    if "install-scope-windows-selftest" not in platform_full_plans["windows"]:
        problems.append("Windows full plan must include the Windows install-scope selftest")
    digest_base = [
        CheckSpec("a", [sys.executable, "-c", "print('a')"]),
        CheckSpec("b", [sys.executable, "-c", "print('b')"]),
    ]
    digest_variants = {
        "order": list(reversed(digest_base)),
        "command": [
            CheckSpec("a", [sys.executable, "-c", "print('changed')"]),
            digest_base[1],
        ],
        "required": [
            CheckSpec("a", [sys.executable, "-c", "print('a')"], required=False),
            digest_base[1],
        ],
        "platform": [
            CheckSpec(
                "a",
                [sys.executable, "-c", "print('a')"],
                platforms=("windows",),
            ),
            digest_base[1],
        ],
        "warning-policy": [
            CheckSpec(
                "a",
                [sys.executable, "-c", "print('a')"],
                warning_policy="coverage_partial",
            ),
            digest_base[1],
        ],
    }
    base_digest = run_all_checks._protected_projection_plan_digest(digest_base)  # noqa: SLF001
    for drift_kind, variant in digest_variants.items():
        if run_all_checks._protected_projection_plan_digest(variant) == base_digest:  # noqa: SLF001
            problems.append(f"plan digest failed to detect {drift_kind} drift")

    original_quick_checks = run_all_checks.quick_checks
    original_run_all_skill_selftests = run_all_checks.run_all_skill_selftests
    original_run_temp_install_check = run_all_checks.run_temp_install_check
    try:
        run_all_checks.quick_checks = lambda: [
            CheckSpec("synthetic-skip", [sys.executable, "-c", "print('SKIP synthetic healthcheck not applicable')"]),
            CheckSpec("synthetic-pass", [sys.executable, "-c", "print('PASS synthetic ok')"]),
        ]
        run_all_checks.run_all_skill_selftests = lambda **_: {
            "name": "unused-selftests",
            "command": "unused",
            "status": "FAIL",
            "returncode": 1,
            "stdout_tail": "",
            "stderr_tail": "quick mode should not run skill selftests",
        }
        run_all_checks.run_temp_install_check = lambda **_: {
            "name": "unused-install",
            "command": "unused",
            "status": "FAIL",
            "returncode": 1,
            "stdout_tail": "",
            "stderr_tail": "quick mode should not run temp install",
        }
        skip_result = run_all_checks.run_checks(mode="quick", check_timeout_seconds=5, check_workers=1)
    finally:
        run_all_checks.quick_checks = original_quick_checks
        run_all_checks.run_all_skill_selftests = original_run_all_skill_selftests
        run_all_checks.run_temp_install_check = original_run_temp_install_check

    skip_checks = {item["name"]: item for item in skip_result.get("checks", [])}
    if skip_result.get("status") != "UNVERIFIED":
        problems.append("required SKIP must make overall run_checks status UNVERIFIED")
    if skip_result.get("completion_decision") != "unverified":
        problems.append("required SKIP must produce completion_decision=unverified")
    if skip_result.get("coverage_complete") is not False:
        problems.append("required SKIP must make coverage incomplete")
    if skip_result.get("required_checks_complete") is not False:
        problems.append("required SKIP must make required_checks_complete false")
    if skip_checks.get("synthetic-skip", {}).get("status") != "SKIP":
        problems.append("exit-0 output starting with SKIP should be classified as SKIP")
    if skip_result.get("summary", {}).get("skipped") != 1:
        problems.append("summary.skipped should count SKIP checks")
    summary_only = run_all_checks.summarize_result(skip_result)
    non_pass_skip = any(
        item.get("name") == "synthetic-skip" and item.get("status") == "SKIP"
        for item in summary_only.get("non_pass_checks", [])
    )
    if "synthetic-skip" not in summary_only.get("skipped_checks", []) and not non_pass_skip:
        problems.append("summary-only JSON should retain skipped checks")
    text_buffer = io.StringIO()
    with redirect_stdout(text_buffer):
        run_all_checks.print_text(skip_result)
    if "skipped=1" not in text_buffer.getvalue():
        problems.append("print_text should display skipped count")
    if "decision=unverified" not in text_buffer.getvalue():
        problems.append("print_text must agree with required SKIP completion decision")

    original_quick_checks = run_all_checks.quick_checks
    try:
        run_all_checks.quick_checks = lambda: [
            CheckSpec(
                "synthetic-optional-skip",
                [sys.executable, "-c", "print('SKIP optional dependency unavailable')"],
                required=False,
            ),
            CheckSpec(
                "synthetic-warning-pass",
                [sys.executable, "-c", "print('WARNING synthetic coverage note')"],
            ),
        ]
        optional_skip_result = run_all_checks.run_checks(
            mode="quick",
            check_timeout_seconds=5,
            check_workers=1,
        )
    finally:
        run_all_checks.quick_checks = original_quick_checks
    if optional_skip_result.get("status") != "PASS":
        problems.append("optional SKIP may retain process status PASS")
    if optional_skip_result.get("completion_decision") != "pass":
        problems.append("optional SKIP may retain completion_decision=pass")
    if optional_skip_result.get("coverage_complete") is not False:
        problems.append("optional SKIP must still make coverage incomplete")
    if optional_skip_result.get("required_checks_complete") is not True:
        problems.append("optional SKIP must not make required checks incomplete")
    optional_summary = run_all_checks.summarize_result(optional_skip_result)
    if not optional_summary.get("diagnostic_warnings"):
        problems.append("summary-only JSON must retain optional SKIP and warning diagnostics")
    if optional_summary.get("coverage_complete") is not False:
        problems.append("summary-only JSON must agree that optional coverage is incomplete")

    original_quick_checks = run_all_checks.quick_checks
    try:
        run_all_checks.quick_checks = lambda: [
            CheckSpec(
                "synthetic-partial-warning",
                [sys.executable, "-c", "print('WARNING validation coverage incomplete')"],
                warning_policy="coverage_partial",
            )
        ]
        partial_warning_result = run_all_checks.run_checks(
            mode="quick",
            check_timeout_seconds=5,
            check_workers=1,
        )
    finally:
        run_all_checks.quick_checks = original_quick_checks
    if partial_warning_result.get("status") != "PARTIAL":
        problems.append("coverage-partial warning must produce status PARTIAL")
    if partial_warning_result.get("completion_decision") != "partial":
        problems.append("coverage-partial warning must produce completion_decision=partial")
    if partial_warning_result.get("coverage_complete") is not False:
        problems.append("coverage-partial warning must make coverage incomplete")

    original_quick_checks = run_all_checks.quick_checks
    original_run_named_checks = run_all_checks.run_named_checks
    try:
        run_all_checks.quick_checks = lambda: [
            CheckSpec("expected-a", [sys.executable, "-c", "pass"]),
            CheckSpec("expected-b", [sys.executable, "-c", "pass"]),
        ]
        run_all_checks.run_named_checks = lambda *_, **__: [
            {
                "name": "expected-a",
                "status": "PASS",
                "returncode": 0,
                "required": True,
                "stdout_tail": "",
                "stderr_tail": "",
            },
            {
                "name": "expected-a",
                "status": "PASS",
                "returncode": 0,
                "required": True,
                "stdout_tail": "",
                "stderr_tail": "",
            },
            {
                "name": "unexpected-c",
                "status": "PASS",
                "returncode": 0,
                "required": True,
                "stdout_tail": "",
                "stderr_tail": "",
            },
        ]
        reconciliation_result = run_all_checks.run_checks(mode="quick")
    finally:
        run_all_checks.quick_checks = original_quick_checks
        run_all_checks.run_named_checks = original_run_named_checks
    reconciliation = reconciliation_result.get("coverage", {}).get("reconciliation", {})
    if reconciliation_result.get("completion_decision") != "unverified":
        problems.append("missing/duplicate/unexpected results must be unverified")
    if reconciliation.get("missing") != ["expected-b"]:
        problems.append("coverage reconciliation did not report the missing result")
    if reconciliation.get("duplicate") != ["expected-a"]:
        problems.append("coverage reconciliation did not report the duplicate result")
    if reconciliation.get("unexpected") != ["unexpected-c"]:
        problems.append("coverage reconciliation did not report the unexpected result")
    if reconciliation_result.get("required_checks_complete") is not False:
        problems.append("required duplicate/missing results must make required checks incomplete")
    if reconciliation_result.get("coverage", {}).get("required", {}).get("passed") != 0:
        problems.append("duplicate required PASS rows must not inflate the canonical passed count")

    pretty_skip = json.dumps({"status": "SKIP", "reason": "fixture"}, indent=2)
    if not run_all_checks.is_skip_output(pretty_skip, ""):
        problems.append("pretty JSON status=SKIP must be classified as skipped")
    if not run_all_checks.is_skip_output(
        "setup complete\nSKIP: optional dependency unavailable\n",
        "",
    ):
        problems.append("a later explicit SKIP line must be classified as skipped")
    mixed_legacy = "PASS suite completed\nSKIP: optional probe\n"
    if run_all_checks.classify_skip_output(mixed_legacy, "") != (False, 1, False):
        problems.append("mixed legacy PASS/SKIP lines must represent nested coverage")
    if run_all_checks.classify_skip_output(
        "setup complete\n[HEALTHCHECK][SKIP] dependency unavailable\n", ""
    ) != (True, 0, False):
        problems.append("a strong healthcheck marker must classify the whole check as skipped")
    for ordinary_log in ("skipped=0", "SKIPPING disabled optional probe"):
        if run_all_checks.is_skip_output(ordinary_log, ""):
            problems.append(f"ordinary skip-related log must not classify the check as SKIP: {ordinary_log}")
    inline_optional = (
        "Business KB bootstrap selftest: PASS "
        "(requirements=52; symlink=SKIP(platform privilege unavailable))"
    )
    if run_all_checks.classify_skip_output(inline_optional, "") != (False, 1, False):
        problems.append("an explicit inline optional SKIP must count as nested coverage")
    if run_all_checks.inline_skip_records(
        "ordinary log: the word SKIP may appear in documentation", ""
    ):
        problems.append("ordinary prose containing SKIP must not create inline skip coverage")
    mixed_skip = 'setup complete\n{"status":"SKIP"}\n'
    if not run_all_checks.is_skip_output(mixed_skip, ""):
        problems.append("a complete JSON status line after setup output must be classified as SKIP")
    structured_test = json.dumps(
        {"status": "PASS", "tests": 3, "skipped": 1},
        indent=2,
    )
    if run_all_checks.nested_test_skip_count(structured_test, "") != 1:
        problems.append("structured skipped test count must be preserved")
    if run_all_checks.nested_test_skip_count(
        'setup complete\n{"status":"PASS","skipped":2}\n',
        "",
    ) != 2:
        problems.append("a complete JSON result line must preserve nested skipped test count")
    task_init_mixed = (
        "PASS ordinary-case\n"
        "SKIP symlink-case: privilege unavailable\n"
        "SUMMARY total=2 passed=1 failed=0 skipped=1\n"
    )
    mixed_classification = run_all_checks.classify_skip_output(task_init_mixed, "")
    if mixed_classification != (False, 1, False):
        problems.append(
            "a valid suite SUMMARY must classify literal case SKIPs as nested coverage"
        )
    all_nested_skipped = (
        "SKIP case-a\nSKIP case-b\n"
        "SUMMARY total=2 passed=0 failed=0 skipped=2\n"
    )
    if run_all_checks.classify_skip_output(all_nested_skipped, "") != (False, 2, False):
        problems.append("an all-skipped executed suite must remain nested coverage, not whole-check SKIP")
    if run_all_checks.classify_skip_output(
        "SUMMARY total=2 passed=2 failed=1 skipped=0\n", ""
    )[2] is not True:
        problems.append("an invalid suite SUMMARY must be ambiguous")
    if run_all_checks.classify_skip_output(
        '{"status":"FAIL"}', "", returncode=1
    ) != (False, 0, False):
        problems.append("structured FAIL with nonzero exit must not be ambiguous")
    if run_all_checks.classify_skip_output(
        '{"status":"FAIL"}', "", returncode=0
    ) != (False, 0, True):
        problems.append("structured FAIL with zero exit must remain ambiguous")
    mixed_subprocess = run_all_checks.run_subprocess(
        "mixed-suite-summary",
        [
            sys.executable,
            "-c",
            (
                "print('PASS ordinary-case'); "
                "print('SKIP symlink-case: privilege unavailable'); "
                "print('SUMMARY total=2 passed=1 failed=0 skipped=1')"
            ),
        ],
        timeout_seconds=5,
    )
    if (
        mixed_subprocess.get("status") != "PASS"
        or mixed_subprocess.get("nested_skipped_test_count") != 1
        or mixed_subprocess.get("coverage_complete") is not False
    ):
        problems.append("run_subprocess must separate executed PASS from nested skipped coverage")
    legacy_mixed_subprocess = run_all_checks.run_subprocess(
        "mixed-legacy-lines",
        [
            sys.executable,
            "-c",
            "print('PASS suite completed'); print('SKIP: optional probe')",
        ],
        timeout_seconds=5,
    )
    if (
        legacy_mixed_subprocess.get("status") != "PASS"
        or legacy_mixed_subprocess.get("nested_skipped_test_count") != 1
        or legacy_mixed_subprocess.get("coverage_complete") is not False
    ):
        problems.append("mixed legacy PASS/SKIP output must retain PASS with incomplete coverage")
    inline_optional_subprocess = run_all_checks.run_subprocess(
        "inline-optional-skip",
        [sys.executable, "-c", f"print({inline_optional!r})"],
        timeout_seconds=5,
    )
    if (
        inline_optional_subprocess.get("status") != "PASS"
        or inline_optional_subprocess.get("nested_skipped_test_count") != 1
        or inline_optional_subprocess.get("coverage_complete") is not False
        or inline_optional_subprocess.get("required_checks_complete") is not True
        or inline_optional_subprocess.get("skipped_checks") != ["symlink"]
        or not any(
            "optional inline skip: symlink (platform privilege unavailable)" in warning
            for warning in inline_optional_subprocess.get("diagnostic_warnings", [])
        )
    ):
        problems.append(
            "inline optional SKIP must retain PASS with structured incomplete optional coverage"
        )
    inline_required_subprocess = run_all_checks.run_subprocess(
        "inline-required-skip",
        [
            sys.executable,
            "-c",
            "print('PASS suite; required:symlink=SKIP(platform privilege unavailable)')",
        ],
        timeout_seconds=5,
    )
    if (
        inline_required_subprocess.get("status") != "UNVERIFIED"
        or inline_required_subprocess.get("nested_skipped_test_count") != 1
        or inline_required_subprocess.get("coverage_complete") is not False
        or inline_required_subprocess.get("required_checks_complete") is not False
        or inline_required_subprocess.get("skipped_checks") != ["symlink"]
    ):
        problems.append(
            "an explicitly required inline SKIP must make required coverage unverified"
        )
    matching_failed_subprocess = run_all_checks.run_subprocess(
        "matching-structured-failure",
        [
            sys.executable,
            "-c",
            "import sys; print('{\"status\":\"FAIL\"}'); sys.exit(1)",
        ],
        timeout_seconds=5,
    )
    matching_failure_warnings = matching_failed_subprocess.get(
        "diagnostic_warnings", []
    )
    if matching_failed_subprocess.get("status") != "FAIL" or any(
        "conflicting or invalid terminal test summary" in warning
        for warning in matching_failure_warnings
    ):
        problems.append("structured FAIL with nonzero exit must be a plain failed check")
    conflicting_failed_subprocess = run_all_checks.run_subprocess(
        "conflicting-structured-failure",
        [sys.executable, "-c", "print('{\"status\":\"FAIL\"}')"],
        timeout_seconds=5,
    )
    conflicting_failure_warnings = conflicting_failed_subprocess.get(
        "diagnostic_warnings", []
    )
    if conflicting_failed_subprocess.get("status") != "UNVERIFIED" or not any(
        "conflicting or invalid terminal test summary" in warning
        for warning in conflicting_failure_warnings
    ):
        problems.append("structured FAIL with zero exit must remain unverified")
    incomplete_child_payload = {
        "status": "PASS",
        "coverage_complete": False,
        "required_checks_complete": False,
        "skipped_checks": ["optional-platform-case"],
        "warnings": ["child coverage is incomplete"],
    }
    incomplete_child_command = [
        sys.executable,
        "-c",
        f"import json; print(json.dumps({incomplete_child_payload!r}))",
    ]
    incomplete_child = run_all_checks.run_subprocess(
        "incomplete-structured-child",
        incomplete_child_command,
        timeout_seconds=5,
    )
    if incomplete_child.get("status") != "UNVERIFIED":
        problems.append("exit-zero child with incomplete required coverage must be unverified")
    if incomplete_child.get("coverage_complete") is not False:
        problems.append("structured child coverage_complete=false must propagate")
    if incomplete_child.get("required_checks_complete") is not False:
        problems.append("structured child required_checks_complete=false must propagate")
    if incomplete_child.get("skipped_checks") != ["optional-platform-case"]:
        problems.append("structured child skipped_checks must propagate")
    if "child coverage is incomplete" not in incomplete_child.get(
        "diagnostic_warnings", []
    ):
        problems.append("structured child warnings must propagate")

    optional_child_payload = {
        "status": "PASS",
        "skipped": 1,
        "coverage_complete": False,
        "required_checks_complete": True,
        "skipped_checks": ["optional-platform-case"],
        "warnings": ["optional child coverage is incomplete"],
    }
    optional_child_command = [
        sys.executable,
        "-c",
        f"import json; print(json.dumps({optional_child_payload!r}))",
    ]
    optional_child = run_all_checks.run_subprocess(
        "optional-structured-child",
        optional_child_command,
        timeout_seconds=5,
    )
    if optional_child.get("status") != "PASS":
        problems.append("exit-zero child with complete required checks must remain pass")
    if optional_child.get("coverage_complete") is not False:
        problems.append("optional child skip must keep overall coverage incomplete")
    if optional_child.get("required_checks_complete") is not True:
        problems.append("optional child skip must preserve explicit required completeness")
    if not optional_child.get("diagnostic_warnings"):
        problems.append("optional child skip must retain a diagnostic warning")

    declared_task_context_skips = (
        task_context_source.declared_snapshot_platform_skips()
    )
    task_context_verbose_fixture = "\n".join(
        [
            *[
                f"{name} (__main__.ProjectContextSnapshotTests.{name}) "
                f"... skipped {reason!r}"
                for name, reason in declared_task_context_skips.items()
            ],
            f"OK (skipped={len(declared_task_context_skips)})",
        ]
    )
    observed_task_context_skips = (
        task_context_source.observed_snapshot_platform_skips(
            "", task_context_verbose_fixture
        )
    )
    if observed_task_context_skips != declared_task_context_skips:
        problems.append(
            "Task Context source entry did not preserve named platform skips"
        )
    drifted_task_context_fixture = (
        task_context_verbose_fixture
        + "\nsynthetic_unknown (__main__.Fixture.synthetic_unknown) "
        + "... skipped 'unknown optionality'\n"
        + f"OK (skipped={len(declared_task_context_skips) + 1})"
    )
    try:
        task_context_source.observed_snapshot_platform_skips(
            "", drifted_task_context_fixture
        )
    except RuntimeError:
        pass
    else:
        problems.append(
            "Task Context source entry must fail closed on undeclared nested skips"
        )

    original_task_context_subprocess_run = task_context_source.subprocess.run
    original_task_context_resolve = task_context_source.test_resolve_and_init
    original_task_context_boundaries = (
        task_context_source.test_fail_closed_boundaries
    )
    original_task_context_removed = task_context_source.test_removed_commands_are_absent
    task_context_boundary_skip = {
        "name": "task-context-boundary-symlink",
        "reason": "symbolic-link creation is unavailable on the current Host",
    }
    try:
        task_context_source.subprocess.run = lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout="",
            stderr=task_context_verbose_fixture,
        )
        task_context_source.test_resolve_and_init = lambda: None
        task_context_source.test_fail_closed_boundaries = lambda: [
            dict(task_context_boundary_skip)
        ]
        task_context_source.test_removed_commands_are_absent = lambda: None
        task_context_output = io.StringIO()
        task_context_error = io.StringIO()
        with redirect_stdout(task_context_output), redirect_stderr(task_context_error):
            task_context_exit = task_context_source.main()
    finally:
        task_context_source.subprocess.run = original_task_context_subprocess_run
        task_context_source.test_resolve_and_init = original_task_context_resolve
        task_context_source.test_fail_closed_boundaries = (
            original_task_context_boundaries
        )
        task_context_source.test_removed_commands_are_absent = (
            original_task_context_removed
        )
    task_context_payloads = run_all_checks.top_level_json_objects(
        task_context_output.getvalue()
    )
    if task_context_exit != 0 or len(task_context_payloads) != 1:
        problems.append(
            "Task Context source entry did not emit one successful coverage result"
        )
    else:
        task_context_payload = task_context_payloads[0]
        expected_task_context_names = [
            *[
                f"project-context-snapshot:{name}"
                for name in declared_task_context_skips
            ],
            task_context_boundary_skip["name"],
        ]
        expected_task_context_count = len(expected_task_context_names)
        if (
            task_context_payload.get("status") != "PASS"
            or task_context_payload.get("skipped") != expected_task_context_count
            or task_context_payload.get("platform_skips")
            != expected_task_context_count
            or task_context_payload.get("skipped_checks")
            != expected_task_context_names
            or task_context_payload.get("coverage_complete") is not False
            or task_context_payload.get("required_checks_complete") is not True
        ):
            problems.append(
                "Task Context source entry lost optional platform coverage"
            )
        task_context_check = run_all_checks.run_subprocess(
            "task-context-coverage-fixture",
            [
                sys.executable,
                "-c",
                f"print({json.dumps(json.dumps(task_context_payload))})",
            ],
            timeout_seconds=5,
        )
        if (
            task_context_check.get("status") != "PASS"
            or task_context_check.get("nested_skipped_test_count")
            != expected_task_context_count
            or task_context_check.get("coverage_complete") is not False
            or task_context_check.get("required_checks_complete") is not True
            or task_context_check.get("skipped_checks")
            != expected_task_context_names
            or len(task_context_check.get("diagnostic_warnings", []))
            < expected_task_context_count
        ):
            problems.append(
                "CheckSpec did not propagate every Task Context optional skip"
            )

    original_quick_checks = run_all_checks.quick_checks
    try:
        run_all_checks.quick_checks = lambda: [
            CheckSpec(
                "incomplete-required-child",
                incomplete_child_command,
                required=True,
            )
        ]
        incomplete_child_result = run_all_checks.run_checks(
            mode="quick",
            check_timeout_seconds=5,
            check_workers=1,
        )
    finally:
        run_all_checks.quick_checks = original_quick_checks
    if incomplete_child_result.get("completion_decision") != "unverified":
        problems.append("required incomplete child must prevent end-to-end completion pass")
    if incomplete_child_result.get("required_checks_complete") is not False:
        problems.append("required incomplete child must keep required coverage incomplete")
    if "incomplete-required-child" not in incomplete_child_result.get(
        "required_incomplete_checks", []
    ):
        problems.append("required incomplete child must be named in incomplete checks")

    original_quick_checks = run_all_checks.quick_checks
    try:
        run_all_checks.quick_checks = lambda: [
            CheckSpec(
                "optional-coverage-required-suite",
                optional_child_command,
                required=True,
            )
        ]
        optional_child_result = run_all_checks.run_checks(
            mode="quick",
            check_timeout_seconds=5,
            check_workers=1,
        )
    finally:
        run_all_checks.quick_checks = original_quick_checks
    if optional_child_result.get("completion_decision") != "pass":
        problems.append("required suite with explicit optional skips may complete")
    if optional_child_result.get("status") != "PASS":
        problems.append("required suite with explicit optional skips must remain PASS")
    if optional_child_result.get("coverage_complete") is not False:
        problems.append("required suite optional skips must keep top-level coverage incomplete")
    if optional_child_result.get("required_checks_complete") is not True:
        problems.append("required suite optional skips must keep required checks complete")
    if not optional_child_result.get("diagnostic_warnings"):
        problems.append("required suite optional skips must retain warnings")

    required_whole_skip_payload = {
        "status": "SKIP",
        "coverage_complete": False,
        "required_checks_complete": True,
        "skipped_checks": ["required-suite"],
    }
    original_quick_checks = run_all_checks.quick_checks
    try:
        run_all_checks.quick_checks = lambda: [
            CheckSpec(
                "required-whole-skip",
                [
                    sys.executable,
                    "-c",
                    f"import json; print(json.dumps({required_whole_skip_payload!r}))",
                ],
                required=True,
            )
        ]
        required_whole_skip_result = run_all_checks.run_checks(
            mode="quick",
            check_timeout_seconds=5,
            check_workers=1,
        )
    finally:
        run_all_checks.quick_checks = original_quick_checks
    if required_whole_skip_result.get("completion_decision") != "unverified":
        problems.append("a whole required suite SKIP must remain unverified")
    if required_whole_skip_result.get("required_checks_complete") is not False:
        problems.append("a whole required suite SKIP must remain required-incomplete")

    malformed_child = run_all_checks.run_subprocess(
        "malformed-structured-child",
        [
            sys.executable,
            "-c",
            "print('{\"status\":\"PASS\",\"coverage_complete\":\"yes\"}')",
        ],
        timeout_seconds=5,
    )
    if malformed_child.get("status") != "UNVERIFIED":
        problems.append("malformed structured child coverage must be unverified")
    warning_fixture = json.dumps(
        {
            "status": "WARN",
            "warnings": [{"path": "fixture.py", "message": "coverage unavailable"}],
        },
        indent=2,
    )
    structured_warnings = run_all_checks.output_warnings(
        warning_fixture,
        "[WARN] secondary\nfixture.py:1: UserWarning: tertiary",
    )
    if len(structured_warnings) < 4:
        problems.append("structured, bracketed, and Python warnings must remain visible")
    if not run_all_checks.output_warnings('{"status":"WARNING"}', ""):
        problems.append("structured status=WARNING must remain visible")
    if not run_all_checks.output_warnings(
        'setup complete\n{"warnings":["mixed stream warning"]}\n',
        "",
    ):
        problems.append("a complete JSON warning line after setup output must remain visible")

    missing_command = run_all_checks.run_subprocess(
        "missing-command",
        ["definitely-not-a-real-healthcheck-command"],
        timeout_seconds=1,
    )
    if missing_command.get("coverage_complete") is not False:
        problems.append("an OS error before execution must make coverage incomplete")
    timed_out_command = run_all_checks.run_subprocess(
        "timed-out-command",
        [sys.executable, "-c", "import time; time.sleep(1)"],
        timeout_seconds=0.02,
    )
    if timed_out_command.get("status") != "TIMEOUT" or timed_out_command.get("coverage_complete") is not False:
        problems.append("a timed-out check must report incomplete coverage")

    original_quick_checks = run_all_checks.quick_checks
    original_run_named_checks = run_all_checks.run_named_checks
    try:
        run_all_checks.quick_checks = lambda: [
            CheckSpec("canonical-required", [sys.executable, "-c", "pass"], required=True)
        ]
        contract_fixtures = (
            ({"status": "PASS", "returncode": 0, "required": False}, "requiredness spoof"),
            ({"status": "ERROR", "returncode": 1, "required": True}, "unknown status"),
            ({"returncode": 0, "required": True}, "missing status"),
            ({"status": "PASS", "returncode": 1, "required": True}, "PASS with nonzero return code"),
            ({"status": "PASS", "returncode": 0, "required": True, "required_checks_complete": False}, "nested required coverage"),
            ({"status": "PASS", "returncode": 0, "required": True}, "missing coverage completeness"),
            ({"status": "PASS", "required": True}, "missing return code"),
            ({"status": "PASS", "returncode": 0, "required": True, "nested_skipped_test_count": "not-an-int"}, "invalid nested skip count"),
        )
        for fixture, label in contract_fixtures:
            row = {
                "name": "canonical-required",
                "command": "fixture",
                "stdout_tail": "",
                "stderr_tail": "",
                **fixture,
            }
            run_all_checks.run_named_checks = lambda *_, _row=row, **__: [dict(_row)]
            contract_result = run_all_checks.run_checks(mode="quick")
            if contract_result.get("completion_decision") == "pass":
                problems.append(f"invalid child result must not pass: {label}")
            if contract_result.get("required_checks_complete") is not False:
                problems.append(f"invalid required child result must remain incomplete: {label}")
    finally:
        run_all_checks.quick_checks = original_quick_checks
        run_all_checks.run_named_checks = original_run_named_checks

    original_quick_checks = run_all_checks.quick_checks
    try:
        run_all_checks.quick_checks = lambda: [
            CheckSpec(
                "optional-nested-skip",
                [sys.executable, "-c", "print('OK (tests=3, skipped=1)')"],
                required=False,
            )
        ]
        optional_nested_result = run_all_checks.run_checks(
            mode="quick",
            check_timeout_seconds=5,
            check_workers=1,
        )
    finally:
        run_all_checks.quick_checks = original_quick_checks
    optional_coverage = optional_nested_result.get("coverage", {}).get("optional", {})
    if optional_nested_result.get("completion_decision") != "pass":
        problems.append("optional nested skip may retain completion_decision=pass")
    if optional_nested_result.get("coverage_complete") is not False:
        problems.append("optional nested skip must make overall coverage incomplete")
    if optional_coverage.get("complete") is not False or optional_coverage.get("skipped") != ["optional-nested-skip"]:
        problems.append("optional coverage detail must expose its nested skipped check")
    if optional_nested_result.get("summary", {}).get("skipped_coverage") != 1:
        problems.append("summary must count checks with nested skipped coverage")
    if "optional-nested-skip" not in run_all_checks.summarize_result(optional_nested_result).get("skipped_checks", []):
        problems.append("summary-only output must retain optional nested skips")

    original_quick_checks = run_all_checks.quick_checks
    original_run_named_checks = run_all_checks.run_named_checks
    try:
        run_all_checks.quick_checks = lambda: [
            CheckSpec(
                "required-child-omits-coverage",
                [sys.executable, "-c", "pass"],
                required=True,
            )
        ]
        run_all_checks.run_named_checks = lambda *_, **__: [{
            "name": "required-child-omits-coverage",
            "command": "fixture",
            "status": "PASS",
            "returncode": 0,
            "nested_skipped_test_count": 1,
            "stdout_tail": "",
            "stderr_tail": "",
        }]
        required_omitted_coverage = run_all_checks.run_checks(mode="quick")

        run_all_checks.quick_checks = lambda: [
            CheckSpec(
                "optional-child-omits-coverage",
                [sys.executable, "-c", "pass"],
                required=False,
            )
        ]
        run_all_checks.run_named_checks = lambda *_, **__: [{
            "name": "optional-child-omits-coverage",
            "command": "fixture",
            "status": "PASS",
            "returncode": 0,
            "skipped_checks": ["nested-optional-fixture"],
            "stdout_tail": "",
            "stderr_tail": "",
        }]
        optional_omitted_coverage = run_all_checks.run_checks(mode="quick")
    finally:
        run_all_checks.quick_checks = original_quick_checks
        run_all_checks.run_named_checks = original_run_named_checks

    if required_omitted_coverage.get("completion_decision") != "unverified":
        problems.append("required nested skip must be unverified when the child omits coverage_complete")
    if required_omitted_coverage.get("coverage_complete") is not False:
        problems.append("required nested skip must derive incomplete coverage from skip facts")
    if required_omitted_coverage.get("required_checks_complete") is not False:
        problems.append("required nested skip must derive incomplete required checks")
    if "required-child-omits-coverage" not in required_omitted_coverage.get("required_incomplete_checks", []):
        problems.append("required nested skip must identify the incomplete canonical check")
    if optional_omitted_coverage.get("completion_decision") != "pass":
        problems.append("optional nested skip may retain pass when the child omits coverage_complete")
    if optional_omitted_coverage.get("coverage_complete") is not False:
        problems.append("optional nested skip must still derive incomplete overall coverage")
    if optional_omitted_coverage.get("required_checks_complete") is not True:
        problems.append("optional nested skip must not make required checks incomplete")
    optional_omitted_detail = optional_omitted_coverage.get("coverage", {}).get("optional", {})
    if optional_omitted_detail.get("complete") is not False:
        problems.append("optional nested skip must derive incomplete optional coverage")

    original_platform_selftest_command = run_all_checks.platform_selftest_command
    original_run_subprocess = run_all_checks.run_subprocess
    try:
        run_all_checks.platform_selftest_command = lambda _script: [sys.executable, "-c", "pass"]
        run_all_checks.run_subprocess = lambda name, command, env=None, timeout_seconds=None: {
            "name": name,
            "command": str(command),
            "status": "TIMEOUT",
            "returncode": 124,
            "coverage_complete": False,
            "diagnostic_warnings": ["fixture child warning"],
            "stdout_tail": "",
            "stderr_tail": "timeout",
        }
        aggregate_timeout = run_all_checks.run_all_skill_selftests(
            timeout_seconds=1,
            selftest_workers=1,
        )
    finally:
        run_all_checks.platform_selftest_command = original_platform_selftest_command
        run_all_checks.run_subprocess = original_run_subprocess
    if aggregate_timeout.get("status") != "TIMEOUT" or aggregate_timeout.get("coverage_complete") is not False:
        problems.append("an all-skill timeout must not aggregate to PASS")
    if not aggregate_timeout.get("diagnostic_warnings"):
        problems.append("all-skill aggregation must propagate child warnings")

    all_skill_names = {
        path.name
        for path in run_all_checks.ROOT.glob("wuyong-*")
        if (path / "SKILL.md").exists()
    }
    optional_coverage_integration = run_all_checks.run_all_skill_selftests(
        timeout_seconds=120,
        selftest_workers=1,
        exclude_skill_names=all_skill_names
        - {"wuyong-architecture", "wuyong-business-knowledge"},
    )
    if optional_coverage_integration.get("status") != "PASS":
        problems.append("Architecture and Business Knowledge real selftests must aggregate as PASS")
    if optional_coverage_integration.get("returncode") != 0:
        problems.append("optional coverage integration must keep a zero aggregate exit")
    if optional_coverage_integration.get("coverage_complete") is not False:
        problems.append("cross-platform and optional-symlink gaps must keep aggregate coverage incomplete")
    if optional_coverage_integration.get("required_checks_complete") is not True:
        problems.append("real optional coverage gaps must not make required checks incomplete")
    if not optional_coverage_integration.get("diagnostic_warnings"):
        problems.append("real optional coverage gaps must retain diagnostic warnings")

    original_projection_validator = run_all_checks.validate_protected_plan_projection
    original_argv = sys.argv
    stdout_buffer = io.StringIO()
    stderr_buffer = io.StringIO()
    try:
        run_all_checks.validate_protected_plan_projection = lambda: ["fixture drift"]
        sys.argv = [str(SOURCE), "--format", "json", "--summary-only"]
        with redirect_stdout(stdout_buffer), redirect_stderr(stderr_buffer):
            projection_exit = run_all_checks.main()
    finally:
        run_all_checks.validate_protected_plan_projection = original_projection_validator
        sys.argv = original_argv
    try:
        projection_payload = json.loads(stdout_buffer.getvalue())
    except json.JSONDecodeError:
        projection_payload = {}
    if projection_exit != 2 or projection_payload.get("completion_decision") != "blocked":
        problems.append("projection mismatch must retain the requested JSON result contract")
    if stderr_buffer.getvalue():
        problems.append("JSON projection mismatch must not fall back to a text-only stderr result")

    platform_text = io.StringIO()
    with redirect_stdout(platform_text):
        run_all_checks.print_text(optional_nested_result)
    if "platform_coverage:" not in platform_text.getvalue() or "not_observed=" not in platform_text.getvalue():
        problems.append("text summary must expose current and unobserved platform coverage")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} healthcheck CheckSpec selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
