#!/usr/bin/env python3
"""Table-driven edge-case selftests for wuyong-optimize-test."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parent.parent
OPTIMIZE_TEST = ROOT / "wuyong-optimize-test" / "scripts" / "optimize_test.py"


SetupFn = Callable[[Path], None]
VerifyFn = Callable[[Path, subprocess.CompletedProcess[str], dict[str, Any]], None]
CommandFn = Callable[[Path], list[str]]
CustomFn = Callable[[Path], None]


def json_arg(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def default_setup(project_root: Path) -> None:
    (project_root / "src" / "auth").mkdir(parents=True, exist_ok=True)
    (project_root / "README.md").write_text("# Sample Project\n", encoding="utf-8")


def create_login_test(project_root: Path) -> None:
    default_setup(project_root)
    test_file = project_root / "test" / "unit" / "login_test.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_login_contract():\n    assert True\n", encoding="utf-8")


def write_manifest(project_root: Path, content: str) -> None:
    default_setup(project_root)
    manifest = project_root / "test" / "test-manifest.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(content, encoding="utf-8")


def command_check(
    project_root: Path,
    *,
    changed_files: list[str],
    test_files: list[str],
    test_mapping: list[dict[str, Any]] | None = None,
    strict: bool = False,
    require_test_file_exists: bool = False,
    require_regression_case: bool = False,
    slice_type: str | None = None,
) -> list[str]:
    args = [
        "check",
        "--implementation-root",
        str(project_root),
        "--changed-files-json",
        json_arg(changed_files),
        "--test-files-json",
        json_arg(test_files),
    ]
    if test_mapping is not None:
        args.extend(["--test-mapping-json", json_arg(test_mapping)])
    if strict:
        args.append("--strict")
    if require_test_file_exists:
        args.append("--require-test-file-exists")
    if require_regression_case:
        args.append("--require-regression-case")
    if slice_type:
        args.extend(["--slice-type", slice_type])
    return args


def command_record(
    project_root: Path,
    *,
    result: str,
    case_id: str = "case-001",
    command: str = "",
    evidence: str = "",
    waived_scope: list[str] | None = None,
    waiver_reason: str = "",
    user_waiver_confirmed: bool = False,
    require_evidence_file_exists: bool = False,
    require_test_file_exists: bool = False,
) -> list[str]:
    args = [
        "record",
        "--implementation-root",
        str(project_root),
        "--case-id",
        case_id,
        "--source-files",
        "src/auth/login.py",
        "--test-files",
        "test/unit/login_test.py",
        "--command",
        command,
        "--result",
        result,
    ]
    if evidence:
        args.extend(["--evidence", evidence])
    if require_evidence_file_exists:
        args.append("--require-evidence-file-exists")
    if require_test_file_exists:
        args.append("--require-test-file-exists")
    if waived_scope:
        args.extend(["--waived-scope", *waived_scope])
    if waiver_reason:
        args.extend(["--waiver-reason", waiver_reason])
    if user_waiver_confirmed:
        args.append("--user-waiver-confirmed")
    return args


def run_cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    full_args = [sys.executable, str(OPTIMIZE_TEST), *args]
    if "--format" not in full_args:
        full_args.extend(["--format", "json"])
    return subprocess.run(full_args, cwd=ROOT, text=True, capture_output=True, check=False)


def parse_payload(completed: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(
            f"stdout was not JSON\nreturncode={completed.returncode}\nstdout={completed.stdout}\nstderr={completed.stderr}"
        ) from exc
    if not isinstance(payload, dict):
        raise AssertionError(f"expected JSON object, got {type(payload).__name__}")
    return payload


def assert_path(payload: dict[str, Any], dotted_path: str, expected: Any) -> None:
    value: Any = payload
    for key in dotted_path.split("."):
        if not isinstance(value, dict) or key not in value:
            raise AssertionError(f"missing field {dotted_path!r} in payload {payload!r}")
        value = value[key]
    if value != expected:
        raise AssertionError(f"{dotted_path}: expected {expected!r}, got {value!r}")


def reason_contains(expected: str) -> VerifyFn:
    def verify(_: Path, __: subprocess.CompletedProcess[str], payload: dict[str, Any]) -> None:
        if expected not in str(payload.get("reason", "")):
            raise AssertionError(f"expected reason containing {expected!r}, got {payload.get('reason')!r}")

    return verify


def waiver_case_fields(_: Path, __: subprocess.CompletedProcess[str], payload: dict[str, Any]) -> None:
    assert_path(payload, "status", "recorded")
    assert_path(payload, "case_result", "waived_by_user")
    assert_path(payload, "case.last_result", "waived_by_user")
    assert_path(payload, "case.waived_scope", ["src/auth/login.py"])
    assert_path(payload, "case.user_waiver_confirmed", True)
    assert_path(payload, "case.fully_verified", False)


def duplicate_case_replaces(project_root: Path) -> None:
    default_setup(project_root)
    first = run_cli(
        command_record(
            project_root,
            result="pass",
            case_id="duplicate-case",
            command="pytest test/unit/login_test.py",
            evidence="codex_artifact/test-evidence/first.txt",
        )
    )
    if first.returncode != 0:
        raise AssertionError(f"first record failed: {first.stdout}\n{first.stderr}")
    second = run_cli(
        command_record(
            project_root,
            result="pass",
            case_id="duplicate-case",
            command="pytest test/unit/login_test.py -k second",
            evidence="codex_artifact/test-evidence/second.txt",
        )
    )
    if second.returncode != 0:
        raise AssertionError(f"second record failed: {second.stdout}\n{second.stderr}")
    manifest = json.loads((project_root / "test" / "test-manifest.json").read_text(encoding="utf-8"))
    matching = [case for case in manifest["cases"] if case.get("case_id") == "duplicate-case"]
    if len(matching) != 1:
        raise AssertionError(f"expected one duplicate-case entry, got {len(matching)}")
    if matching[0]["command"] != "pytest test/unit/login_test.py -k second":
        raise AssertionError("duplicate case was not replaced by the latest record")
    if matching[0]["evidence"] != "codex_artifact/test-evidence/second.txt":
        raise AssertionError("duplicate case evidence was not replaced")


def create_local_evidence(project_root: Path) -> None:
    default_setup(project_root)
    evidence = project_root / "codex_artifact" / "test-evidence" / "pass.txt"
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_text("PASS\n", encoding="utf-8")


@dataclass(frozen=True)
class Case:
    name: str
    command: CommandFn | None = None
    setup: SetupFn = default_setup
    expect_exit: int = 0
    expect_status: str | None = None
    expect_gaps: tuple[str, ...] = ()
    verify: VerifyFn | None = None
    custom: CustomFn | None = None
    expect_fields: dict[str, Any] = field(default_factory=dict)


CASES: tuple[Case, ...] = (
    Case(
        name="mapping_cannot_create_actual_test_update",
        command=lambda project: command_check(
            project,
            changed_files=["src/payments/charge.py"],
            test_files=[],
            test_mapping=[
                {
                    "source_file": "src/payments/charge.py",
                    "test_files": ["test/unit/charge_test.py"],
                    "case_type": "regression",
                }
            ],
        ),
        expect_exit=1,
        expect_status="fail",
        expect_gaps=("mapped_test_not_in_actual_test_updates", "missing_test_cochange"),
        expect_fields={
            "actual_test_updates": [],
            "mapped_tests_not_in_actual_test_updates": ["test/unit/charge_test.py"],
        },
    ),
    Case(
        name="require_test_file_exists_blocks_missing_file",
        command=lambda project: command_check(
            project,
            changed_files=["src/auth/login.py"],
            test_files=["test/unit/login_test.py"],
            test_mapping=[
                {
                    "source_file": "src/auth/login.py",
                    "test_files": ["test/unit/login_test.py"],
                    "acceptance": ["negative invalid login is rejected"],
                }
            ],
            require_test_file_exists=True,
        ),
        expect_exit=1,
        expect_status="fail",
        expect_gaps=("test_file_not_found",),
        expect_fields={"missing_test_files": ["test/unit/login_test.py"]},
    ),
    Case(
        name="require_test_file_exists_accepts_existing_file",
        setup=create_login_test,
        command=lambda project: command_check(
            project,
            changed_files=["src/auth/login.py"],
            test_files=["test/unit/login_test.py"],
            test_mapping=[
                {
                    "source_file": "src/auth/login.py",
                    "test_files": ["test/unit/login_test.py"],
                    "acceptance": ["negative invalid login is rejected"],
                }
            ],
            require_test_file_exists=True,
        ),
        expect_exit=0,
        expect_status="cochange_present",
        expect_fields={"missing_test_files": []},
    ),
    Case(
        name="strict_requires_test_file_exists",
        command=lambda project: command_check(
            project,
            changed_files=["src/auth/login.py"],
            test_files=["test/unit/login_test.py"],
            test_mapping=[
                {
                    "source_file": "src/auth/login.py",
                    "test_files": ["test/unit/login_test.py"],
                    "case_type": "regression",
                    "acceptance": ["negative invalid login is rejected"],
                }
            ],
            strict=True,
        ),
        expect_exit=1,
        expect_status="fail",
        expect_gaps=("test_file_not_found",),
    ),
    Case(
        name="explicit_mapping_omits_behavior_source_fails",
        setup=create_login_test,
        command=lambda project: command_check(
            project,
            changed_files=["src/auth/login.py", "src/auth/session.py"],
            test_files=["test/unit/login_test.py"],
            test_mapping=[
                {
                    "source_file": "src/auth/login.py",
                    "test_files": ["test/unit/login_test.py"],
                    "case_type": "regression",
                    "acceptance": ["negative invalid login is rejected"],
                }
            ],
        ),
        expect_exit=1,
        expect_status="fail",
        expect_gaps=("missing_source_test_mapping", "missing_negative_case"),
        expect_fields={
            "missing_source_mappings": ["src/auth/session.py"],
            "missing_negative_case_files": ["src/auth/session.py"],
        },
    ),
    Case(
        name="full_diff_splits_test_files_from_changed_files",
        setup=create_login_test,
        command=lambda project: command_check(
            project,
            changed_files=["src/auth/login.py", "test/unit/login_test.py"],
            test_files=[],
            test_mapping=[
                {
                    "source_file": "src/auth/login.py",
                    "test_files": ["test/unit/login_test.py"],
                    "case_type": "regression",
                    "acceptance": ["negative invalid login is rejected"],
                }
            ],
            strict=True,
        ),
        expect_exit=0,
        expect_status="cochange_present",
        expect_fields={
            "actual_test_updates": ["test/unit/login_test.py"],
            "changed_test_files": ["test/unit/login_test.py"],
            "legacy_test_updates": [],
        },
    ),
    Case(
        name="full_diff_does_not_treat_test_file_as_behavior",
        command=lambda project: command_check(
            project,
            changed_files=["test/unit/login_test.py"],
            test_files=[],
        ),
        expect_exit=0,
        expect_status="not-applicable",
        expect_fields={"changed_code_files": [], "changed_test_files": ["test/unit/login_test.py"]},
    ),
    Case(
        name="legacy_tests_are_classified_but_do_not_satisfy_project_test_root",
        command=lambda project: command_check(
            project,
            changed_files=["src/auth/login.py", "tests/login_test.py"],
            test_files=[],
        ),
        expect_exit=1,
        expect_status="fail",
        expect_gaps=("missing_test_cochange", "missing_source_test_mapping"),
        expect_fields={"legacy_test_updates": ["tests/login_test.py"], "actual_test_updates": []},
    ),
    Case(
        name="strict_conditional_pending_returns_nonzero",
        setup=create_login_test,
        command=lambda project: command_check(
            project,
            changed_files=["src/auth/login.py", "package.json"],
            test_files=["test/unit/login_test.py"],
            test_mapping=[
                {
                    "source_file": "src/auth/login.py",
                    "test_files": ["test/unit/login_test.py"],
                    "acceptance": ["negative invalid login is rejected"],
                }
            ],
            strict=True,
        ),
        expect_exit=2,
        expect_status="conditional-pending",
        expect_gaps=("needs_classification",),
    ),
    Case(
        name="bugfix_requires_regression_case",
        setup=create_login_test,
        command=lambda project: command_check(
            project,
            changed_files=["src/auth/login.py"],
            test_files=["test/unit/login_test.py"],
            test_mapping=[
                {
                    "source_file": "src/auth/login.py",
                    "test_files": ["test/unit/login_test.py"],
                    "case_type": "unit",
                    "acceptance": ["negative invalid login is rejected"],
                }
            ],
            slice_type="bugfix",
        ),
        expect_exit=1,
        expect_status="fail",
        expect_gaps=("missing_regression_case",),
    ),
    Case(
        name="sensitive_source_requires_negative_case",
        setup=create_login_test,
        command=lambda project: command_check(
            project,
            changed_files=["src/auth/login.py"],
            test_files=["test/unit/login_test.py"],
            test_mapping=[{"source_file": "src/auth/login.py", "test_files": ["test/unit/login_test.py"], "case_type": "regression"}],
        ),
        expect_exit=0,
        expect_status="conditional-pending",
        expect_gaps=("missing_negative_case",),
        expect_fields={"missing_negative_case_files": ["src/auth/login.py"]},
    ),
    Case(
        name="negative_case_cannot_be_satisfied_by_evidence_name",
        setup=create_login_test,
        command=lambda project: command_check(
            project,
            changed_files=["src/auth/login.py"],
            test_files=["test/unit/login_test.py"],
            test_mapping=[
                {
                    "source_file": "src/auth/login.py",
                    "test_files": ["test/unit/login_test.py"],
                    "case_type": "regression",
                    "evidence": "codex_artifact/test-evidence/negative-output.txt",
                }
            ],
        ),
        expect_exit=0,
        expect_status="conditional-pending",
        expect_gaps=("missing_negative_case",),
        expect_fields={"missing_negative_case_files": ["src/auth/login.py"]},
    ),
    Case(
        name="sensitive_source_accepts_negative_case",
        setup=create_login_test,
        command=lambda project: command_check(
            project,
            changed_files=["src/auth/login.py"],
            test_files=["test/unit/login_test.py"],
            test_mapping=[
                {
                    "source_file": "src/auth/login.py",
                    "test_files": ["test/unit/login_test.py"],
                    "case_type": "regression",
                    "acceptance": ["negative invalid login is rejected"],
                }
            ],
        ),
        expect_exit=0,
        expect_status="cochange_present",
        expect_fields={"missing_negative_case_files": []},
    ),
    Case(
        name="author_path_does_not_require_negative_case",
        setup=create_login_test,
        command=lambda project: command_check(
            project,
            changed_files=["src/author/profile.py"],
            test_files=["test/unit/login_test.py"],
            test_mapping=[
                {
                    "source_file": "src/author/profile.py",
                    "test_files": ["test/unit/login_test.py"],
                    "case_type": "regression",
                }
            ],
        ),
        expect_exit=0,
        expect_status="cochange_present",
        expect_fields={"missing_negative_case_files": []},
    ),
    Case(
        name="heuristic_stem_match_requires_confirmation",
        command=lambda project: command_check(
            project,
            changed_files=["src/user.py"],
            test_files=["test/unit/superuser_test.py"],
        ),
        expect_exit=0,
        expect_status="conditional-pending",
        expect_gaps=("heuristic_mapping_requires_confirmation",),
        expect_fields={"mapping_confirmation_required": True},
    ),
    Case(
        name="waived_by_user_requires_scope_reason_confirmation",
        command=lambda project: command_record(project, result="waived_by_user"),
        expect_exit=2,
        expect_status="blocked",
        expect_gaps=("missing_waived_scope", "missing_waiver_reason", "missing_user_waiver_confirmation"),
    ),
    Case(
        name="waived_by_user_records_scope_and_not_fully_verified",
        command=lambda project: command_record(
            project,
            result="waived_by_user",
            waived_scope=["src/auth/login.py"],
            waiver_reason="user accepted risk for this regression scope",
            user_waiver_confirmed=True,
        ),
        expect_exit=0,
        expect_status="recorded",
        verify=waiver_case_fields,
    ),
    Case(
        name="record_fail_is_recorded_not_pass",
        command=lambda project: command_record(project, result="fail", command="pytest test/unit/login_test.py"),
        expect_exit=0,
        expect_status="recorded",
        expect_fields={"case_result": "fail"},
        verify=lambda _project, _completed, payload: assert_path(payload, "case.last_result", "fail"),
    ),
    Case(
        name="manifest_invalid_json_blocks",
        setup=lambda project: write_manifest(project, "{bad json"),
        command=lambda project: command_check(project, changed_files=["src/auth/login.py"], test_files=[]),
        expect_exit=2,
        expect_status="blocked",
        verify=reason_contains("manifest_invalid_json"),
    ),
    Case(
        name="manifest_cases_not_array_blocks",
        setup=lambda project: write_manifest(project, json_arg({"schema_version": "1.0", "test_root": "test", "cases": {}})),
        command=lambda project: command_check(project, changed_files=["src/auth/login.py"], test_files=[]),
        expect_exit=2,
        expect_status="blocked",
        verify=reason_contains("manifest_cases_not_array"),
    ),
    Case(
        name="manifest_wrong_test_root_blocks",
        setup=lambda project: write_manifest(project, json_arg({"schema_version": "1.0", "test_root": "tests", "cases": []})),
        command=lambda project: command_check(project, changed_files=["src/auth/login.py"], test_files=[]),
        expect_exit=2,
        expect_status="blocked",
        verify=reason_contains("manifest_test_root_mismatch"),
    ),
    Case(
        name="manifest_schema_version_mismatch_blocks",
        setup=lambda project: write_manifest(project, json_arg({"schema_version": "0.9", "test_root": "test", "cases": []})),
        command=lambda project: command_check(project, changed_files=["src/auth/login.py"], test_files=[]),
        expect_exit=2,
        expect_status="blocked",
        verify=reason_contains("manifest_schema_version_mismatch"),
    ),
    Case(
        name="duplicate_case_id_replaces_existing_entry",
        custom=duplicate_case_replaces,
    ),
    Case(
        name="absolute_path_input_is_blocked",
        command=lambda project: command_check(project, changed_files=[str((project / "src" / "auth" / "login.py").resolve())], test_files=[]),
        expect_exit=2,
        expect_status="blocked",
        verify=reason_contains("absolute_path_not_allowed"),
    ),
    Case(
        name="explicit_mapping_source_outside_behavior_blocks",
        command=lambda project: command_check(
            project,
            changed_files=["src/auth/login.py"],
            test_files=["test/unit/login_test.py"],
            test_mapping=[{"source_file": "src/auth/other.py", "test_files": ["test/unit/login_test.py"]}],
        ),
        expect_exit=2,
        expect_status="blocked",
        verify=reason_contains("mapping_source_outside_behavior_files"),
    ),
    Case(
        name="mapped_test_outside_project_test_root_fails",
        command=lambda project: command_check(
            project,
            changed_files=["src/auth/login.py"],
            test_files=["tests/login_test.py"],
            test_mapping=[{"source_file": "src/auth/login.py", "test_files": ["tests/login_test.py"]}],
        ),
        expect_exit=1,
        expect_status="fail",
        expect_gaps=("test_outside_project_test_root", "mapped_test_outside_project_test_root"),
    ),
    Case(
        name="migration_only_requires_classification",
        command=lambda project: command_check(project, changed_files=["migrations/001_add_users.sql"], test_files=[]),
        expect_exit=2,
        expect_status="partial",
        expect_gaps=("needs_classification",),
    ),
    Case(
        name="record_pass_rejects_absolute_evidence_outside_artifacts",
        command=lambda project: command_record(
            project,
            result="pass",
            command="pytest test/unit/login_test.py",
            evidence=str((project / "tmp-output.txt").resolve()),
        ),
        expect_exit=1,
        expect_status="unverified",
        expect_gaps=("missing_or_invalid_artifact_evidence",),
    ),
    Case(
        name="record_pass_requires_existing_evidence_file_when_requested",
        command=lambda project: command_record(
            project,
            result="pass",
            command="pytest test/unit/login_test.py",
            evidence="codex_artifact/test-evidence/missing.txt",
            require_evidence_file_exists=True,
        ),
        expect_exit=1,
        expect_status="unverified",
        expect_gaps=("evidence_file_not_found",),
    ),
    Case(
        name="record_pass_requires_existing_test_file_when_requested",
        command=lambda project: command_record(
            project,
            result="pass",
            command="pytest test/unit/login_test.py",
            evidence="codex_artifact/test-evidence/pass.txt",
            require_test_file_exists=True,
        ),
        expect_exit=1,
        expect_status="unverified",
        expect_gaps=("test_file_not_found",),
    ),
    Case(
        name="record_pass_accepts_existing_evidence_file_when_requested",
        setup=create_local_evidence,
        command=lambda project: command_record(
            project,
            result="pass",
            command="pytest test/unit/login_test.py",
            evidence="codex_artifact/test-evidence/pass.txt",
            require_evidence_file_exists=True,
        ),
        expect_exit=0,
        expect_status="recorded",
        expect_fields={"case_result": "pass"},
    ),
)


def run_case(case: Case) -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-gate.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        if case.custom is not None:
            case.custom(project_root)
            return
        case.setup(project_root)
        if case.command is None:
            raise AssertionError(f"{case.name}: missing command")
        completed = run_cli(case.command(project_root))
        payload = parse_payload(completed)
        if completed.returncode != case.expect_exit:
            raise AssertionError(
                f"{case.name}: expected exit {case.expect_exit}, got {completed.returncode}\n"
                f"stdout={completed.stdout}\nstderr={completed.stderr}"
            )
        if case.expect_status is not None and payload.get("status") != case.expect_status:
            raise AssertionError(f"{case.name}: expected status {case.expect_status!r}, got {payload.get('status')!r}")
        gaps = payload.get("gaps", [])
        for gap in case.expect_gaps:
            if gap not in gaps:
                raise AssertionError(f"{case.name}: missing gap {gap!r}; gaps={gaps!r}")
        for field_name, expected in case.expect_fields.items():
            actual = payload.get(field_name)
            if actual != expected:
                raise AssertionError(f"{case.name}: {field_name} expected {expected!r}, got {actual!r}")
        if case.verify is not None:
            case.verify(project_root, completed, payload)


def main() -> int:
    failures: list[str] = []
    for case in CASES:
        try:
            run_case(case)
        except Exception as exc:  # noqa: BLE001 - selftest summary boundary.
            failures.append(f"{case.name}: {exc}")
    if failures:
        print("FAIL wuyong-optimize-test gate table selftest", file=sys.stderr)
        for failure in failures:
            print(f"- {failure}", file=sys.stderr)
        return 1
    print(f"PASS wuyong-optimize-test gate table selftest ({len(CASES)} cases)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
