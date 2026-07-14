#!/usr/bin/env python3
"""Table-driven edge-case selftests for wuyong-optimize-test."""

from __future__ import annotations

import hashlib
import json
import os
import io
import runpy
from contextlib import redirect_stdout
from unittest import mock
from collections import Counter
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parent.parent
OPTIMIZE_TEST = ROOT / "wuyong-optimize-test" / "scripts" / "optimize_test.py"
SELFTEST_ROOT = ROOT / "wuyong-optimize-test" / "selftests"
ADAPTER_FIXTURE_NAMES = (
    "valid-confirmed-tests-location.json",
    "valid-confirmed-src-test-location.json",
    "valid-confirmed-colocated-go-test.json",
    "invalid-detected-only-tests-location.json",
    "invalid-confirmed-location-outside-root.json",
    "invalid-confirmed-location-junction-outside-root.json",
    "invalid-test-change-contract-link-outside-root.json",
    "invalid-pass-without-command-or-evidence.json",
)
OUTPUT_CONTRACT_FIELDS = (
    "canonical_test_root",
    "test_root_status",
    "test_location_decision",
    "execution_test_locations",
    "detected_test_locations",
    "colocated_test_patterns",
    "inline_test_patterns",
    "boundary_status",
    "manifest_schema_version",
    "fully_verified",
)
READ_ONLY_OPERATIONS = {"plan", "check"}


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


def write_project_file(project_root: Path, relative_path: str, content: str) -> Path:
    path = project_root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def create_tests_location(project_root: Path) -> None:
    default_setup(project_root)
    write_project_file(project_root, "tests/unit/test_login.py", "def test_login():\n    assert True\n")
    write_project_file(project_root, "tests/unit/test_user.py", "def test_user():\n    assert True\n")


def create_src_test_location(project_root: Path) -> None:
    default_setup(project_root)
    write_project_file(project_root, "src/main/java/Login.java", "final class Login {}\n")
    write_project_file(project_root, "src/test/java/LoginTest.java", "final class LoginTest {}\n")


def create_colocated_tests(project_root: Path) -> None:
    default_setup(project_root)
    write_project_file(project_root, "pkg/login.go", "package pkg\n")
    write_project_file(project_root, "pkg/login_test.go", "package pkg\n")
    write_project_file(project_root, "src/lib.rs", "pub fn value() -> i32 { 1 }\n")
    write_project_file(project_root, "src/lib_test.rs", "#[test]\nfn value_is_one() {}\n")


def create_full_legacy_manifest(project_root: Path) -> None:
    default_setup(project_root)
    test_root = project_root / "test"
    for child in ("cases", "fixtures", "unit", "integration", "regression", "e2e", "reports"):
        (test_root / child).mkdir(parents=True, exist_ok=True)
    (test_root / "README.md").write_text(
        "# Project Test Root\n\n"
        "This directory is managed by the Test Co-change Gate. Keep behavior tests, fixtures, reports, and the test manifest here.\n",
        encoding="utf-8",
    )
    manifest = {
        "schema_version": "1.0",
        "project": project_root.name,
        "test_root": "test",
        "cases": [],
    }
    (test_root / "test-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    write_project_file(project_root, "test/unit/login_test.py", "def test_login_contract():\n    assert True\n")


def create_canonical_test_location(project_root: Path) -> None:
    create_full_legacy_manifest(project_root)


def create_external_tests_location(project_root: Path, *, directory_name: str = "external-tests") -> Path:
    default_setup(project_root)
    external = project_root.parent / directory_name
    external.mkdir(parents=True, exist_ok=True)
    (external / "sentinel.txt").write_text("outside target must survive link cleanup\n", encoding="utf-8")
    (external / "test_user.py").write_text("def test_external():\n    assert True\n", encoding="utf-8")
    return external


def create_directory_link(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(target, link, target_is_directory=True)
        return
    except OSError as exc:
        if os.name != "nt":
            raise AssertionError(f"cannot create directory symlink: {exc}") from exc
    completed = subprocess.run(
        ["cmd", "/d", "/c", "mklink", "/J", str(link), str(target)],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0 or not link.exists():
        raise AssertionError(
            f"cannot create Windows junction: rc={completed.returncode} stdout={completed.stdout!r} stderr={completed.stderr!r}"
        )


def remove_directory_link(link: Path) -> None:
    if link.is_symlink():
        link.unlink()
    elif link.exists():
        os.rmdir(link)


def create_junction_tests_location(project_root: Path) -> None:
    external = create_external_tests_location(project_root, directory_name="junction-external-tests")
    create_directory_link(project_root / "tests-junction", external)


def create_contract_file_link(project_root: Path) -> None:
    create_full_legacy_manifest(project_root)
    external = project_root.parent / "external-contract-target"
    external.mkdir(parents=True, exist_ok=True)
    (external / "sentinel.txt").write_text("contract target must survive link cleanup\n", encoding="utf-8")
    (external / "contract.json").write_text("{}\n", encoding="utf-8")
    # Windows directory junctions are available without symlink privilege. The
    # link deliberately occupies the exact contract path so boundary handling
    # cannot pass merely because the canonical test root itself is in-project.
    create_directory_link(project_root / "test" / "test-change-contract.json", external)


def is_link_like(path: Path) -> bool:
    is_junction = getattr(path, "is_junction", None)
    return path.is_symlink() or bool(callable(is_junction) and is_junction())


def tree_snapshot(project_root: Path) -> tuple[tuple[str, str, str], ...]:
    if not project_root.exists():
        return ()
    rows: list[tuple[str, str, str]] = []
    for current, directory_names, file_names in os.walk(project_root, followlinks=False):
        current_path = Path(current)
        retained_directories: list[str] = []
        for name in sorted(directory_names):
            path = current_path / name
            relative = path.relative_to(project_root).as_posix()
            if is_link_like(path):
                rows.append(("link", relative, str(path.resolve(strict=False))))
            else:
                rows.append(("directory", relative, ""))
                retained_directories.append(name)
        directory_names[:] = retained_directories
        for name in sorted(file_names):
            path = current_path / name
            relative = path.relative_to(project_root).as_posix()
            if is_link_like(path):
                rows.append(("link", relative, str(path.resolve(strict=False))))
            else:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                rows.append(("file", relative, digest))
    return tuple(sorted(rows))


def write_manifest(project_root: Path, content: str) -> None:
    default_setup(project_root)
    manifest = project_root / "test" / "test-manifest.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(content, encoding="utf-8")


def command_init(
    project_root: Path,
    *,
    initialize_test_root: bool = False,
    policy_decision: str | None = None,
    slice_type: str | None = None,
) -> list[str]:
    args = [
        "init",
        "--implementation-root",
        str(project_root),
        "--project-slug",
        project_root.name,
    ]
    if initialize_test_root:
        args.append("--initialize-test-root")
    if policy_decision:
        args.extend(["--policy-decision", policy_decision])
    if slice_type:
        args.extend(["--slice-type", slice_type])
    return args


def command_plan(
    project_root: Path,
    *,
    changed_files: list[str],
    execution_test_locations: list[dict[str, Any]] | None = None,
) -> list[str]:
    args = ["plan", "--implementation-root", str(project_root), "--changed-files-json", json_arg(changed_files)]
    if execution_test_locations is not None:
        args.extend(["--execution-test-locations-json", json_arg(execution_test_locations)])
    return args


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
    execution_test_locations: list[dict[str, Any]] | None = None,
    initialize_test_root: bool = False,
    policy_decision: str | None = None,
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
    if execution_test_locations is not None:
        args.extend(["--execution-test-locations-json", json_arg(execution_test_locations)])
    if initialize_test_root:
        args.append("--initialize-test-root")
    if policy_decision:
        args.extend(["--policy-decision", policy_decision])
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
    source_files: list[str] | None = None,
    test_files: list[str] | None = None,
    execution_test_locations: list[dict[str, Any]] | None = None,
    initialize_test_root: bool = False,
    policy_decision: str | None = None,
    slice_type: str | None = None,
) -> list[str]:
    source_values = source_files or ["src/auth/login.py"]
    test_values = test_files or ["test/unit/login_test.py"]
    args = [
        "record",
        "--implementation-root",
        str(project_root),
        "--case-id",
        case_id,
        "--source-files",
        *source_values,
        "--test-files",
        *test_values,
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
    if execution_test_locations is not None:
        args.extend(["--execution-test-locations-json", json_arg(execution_test_locations)])
    if initialize_test_root:
        args.append("--initialize-test-root")
    if policy_decision:
        args.extend(["--policy-decision", policy_decision])
    if slice_type:
        args.extend(["--slice-type", slice_type])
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


class AdapterContractFailure(AssertionError):
    def __init__(self, category: str, message: str) -> None:
        super().__init__(message)
        self.category = category


def adapter_fail(category: str, message: str) -> None:
    raise AdapterContractFailure(category, message)


def parse_adapter_payload(completed: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    try:
        return parse_payload(completed)
    except AssertionError as exc:
        if "unrecognized arguments" in completed.stderr or "invalid choice" in completed.stderr:
            adapter_fail(
                "unsupported_cli_fields",
                f"future Test Root Adapter CLI is unavailable: stderr={completed.stderr.strip()!r}",
            )
        adapter_fail("missing_output_contract", str(exc))
    raise AssertionError("unreachable")


def load_adapter_fixtures() -> list[dict[str, Any]]:
    fixtures: list[dict[str, Any]] = []
    for name in ADAPTER_FIXTURE_NAMES:
        fixture_path = SELFTEST_ROOT / name
        source_path = SELFTEST_ROOT / f"{name}.source"
        if not fixture_path.is_file() or not source_path.is_file():
            adapter_fail("fixture_integrity", f"missing fixture/source pair for {name}")
        fixture_bytes = fixture_path.read_bytes()
        source_bytes = source_path.read_bytes()
        if fixture_bytes != source_bytes:
            adapter_fail("fixture_integrity", f"fixture/source bytes differ for {name}")
        try:
            fixture = json.loads(fixture_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            adapter_fail("fixture_integrity", f"invalid fixture JSON for {name}: {exc}")
        if not isinstance(fixture, dict) or fixture.get("case_id") != name.removesuffix(".json"):
            adapter_fail("fixture_integrity", f"fixture identity mismatch for {name}")
        fixtures.append(fixture)
    return fixtures


SETUP_FUNCTIONS: dict[str, SetupFn] = {
    "canonical_test_location": create_canonical_test_location,
    "tests_location": create_tests_location,
    "src_test_location": create_src_test_location,
    "colocated_go_test": create_colocated_tests,
    "external_tests_location": create_external_tests_location,
    "junction_tests_location": create_junction_tests_location,
    "contract_file_link": create_contract_file_link,
}


def fixture_command(project_root: Path, fixture: dict[str, Any]) -> list[str]:
    operation = str(fixture.get("operation") or "")
    raw_locations = fixture.get("execution_test_locations")
    locations = raw_locations if isinstance(raw_locations, list) and raw_locations else None
    if operation == "check":
        raw_mapping = fixture.get("test_mapping")
        mapping = raw_mapping if isinstance(raw_mapping, list) else None
        return command_check(
            project_root,
            changed_files=[str(item) for item in fixture.get("changed_files") or []],
            test_files=[str(item) for item in fixture.get("test_files") or []],
            test_mapping=mapping,
            execution_test_locations=locations,
        )
    if operation == "plan":
        return command_plan(
            project_root,
            changed_files=[str(item) for item in fixture.get("changed_files") or []],
            execution_test_locations=locations,
        )
    if operation == "record":
        return command_record(
            project_root,
            result=str(fixture.get("result") or "pass"),
            case_id=str(fixture.get("case_id") or "adapter-case"),
            command=str(fixture.get("command") or ""),
            evidence=str(fixture.get("evidence") or ""),
            source_files=[str(item) for item in fixture.get("source_files") or []],
            test_files=[str(item) for item in fixture.get("test_files") or []],
            execution_test_locations=locations,
        )
    adapter_fail("fixture_integrity", f"unsupported fixture operation: {operation!r}")
    raise AssertionError("unreachable")


def assert_adapter_output_contract(
    payload: dict[str, Any],
    *,
    expected_decision: str,
    expected_boundary: str,
    expected_fully_verified: bool,
    expected_root_status: str | None = None,
    expected_schema_version: str | None = None,
    expected_location_paths: dict[str, list[str]] | None = None,
    required_location_entries: dict[str, list[dict[str, Any]]] | None = None,
    category: str = "boundary_location_decision",
) -> None:
    missing = [field for field in OUTPUT_CONTRACT_FIELDS if field not in payload]
    if missing:
        adapter_fail(category, f"missing Test Root Adapter output fields: {missing}")
    if payload.get("canonical_test_root") != "test":
        adapter_fail(category, f"canonical_test_root must remain 'test': {payload.get('canonical_test_root')!r}")
    if expected_root_status is not None and payload.get("test_root_status") != expected_root_status:
        adapter_fail(
            category,
            f"test_root_status expected {expected_root_status!r}, got {payload.get('test_root_status')!r}",
        )
    if expected_root_status is None and payload.get("test_root_status") not in {"existing", "missing", "initialized"}:
        adapter_fail(category, f"invalid test_root_status: {payload.get('test_root_status')!r}")
    if payload.get("test_location_decision") != expected_decision:
        adapter_fail(
            category,
            f"test_location_decision expected {expected_decision!r}, got {payload.get('test_location_decision')!r}",
        )
    if payload.get("boundary_status") != expected_boundary:
        adapter_fail(category, f"boundary_status expected {expected_boundary!r}, got {payload.get('boundary_status')!r}")
    if expected_schema_version is not None and payload.get("manifest_schema_version") != expected_schema_version:
        adapter_fail(
            category,
            f"manifest_schema_version expected {expected_schema_version!r}, got {payload.get('manifest_schema_version')!r}",
        )
    if expected_schema_version is None and payload.get("manifest_schema_version") not in {"1.0", "1.1"}:
        adapter_fail(category, f"invalid manifest_schema_version: {payload.get('manifest_schema_version')!r}")
    actual_location_paths: dict[str, list[str]] = {}
    for field in (
        "execution_test_locations",
        "detected_test_locations",
        "colocated_test_patterns",
        "inline_test_patterns",
    ):
        collection = payload.get(field)
        if not isinstance(collection, list):
            adapter_fail(category, f"{field} must be a list")
        paths: list[str] = []
        for index, item in enumerate(collection):
            if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not item["path"]:
                adapter_fail(category, f"{field}[{index}] must be an object with a non-empty path")
            paths.append(str(item["path"]))
        actual_location_paths[field] = paths
    if expected_location_paths is not None:
        for field in (
            "execution_test_locations",
            "detected_test_locations",
            "colocated_test_patterns",
            "inline_test_patterns",
        ):
            expected_paths = expected_location_paths.get(field)
            if not isinstance(expected_paths, list) or not all(isinstance(item, str) for item in expected_paths):
                adapter_fail("fixture_integrity", f"expected.location_paths.{field} must be a string list")
            if actual_location_paths[field] != expected_paths:
                adapter_fail(
                    category,
                    f"{field} paths expected {expected_paths!r}, got {actual_location_paths[field]!r}",
                )
        canonical_entries = [
            item
            for item in payload["execution_test_locations"]
            if item.get("path") == "test"
            and item.get("kind") == "directory"
            and item.get("status") == "canonical"
            and item.get("source") == "fixed-policy"
        ]
        if "test" in expected_location_paths["execution_test_locations"] and len(canonical_entries) != 1:
            adapter_fail(category, "execution_test_locations must contain exactly one fixed canonical test entry")
        detected_entries = payload["detected_test_locations"]
        if any(item.get("status") != "detected" for item in detected_entries):
            adapter_fail(category, "detected_test_locations entries must have status='detected'")
    for field, expected_entries in (required_location_entries or {}).items():
        actual_entries = payload.get(field) or []
        for expected_entry in expected_entries:
            if not any(all(actual.get(key) == value for key, value in expected_entry.items()) for actual in actual_entries):
                adapter_fail(category, f"{field} is missing confirmed entry {expected_entry!r}")
    if payload.get("fully_verified") is not expected_fully_verified:
        adapter_fail(
            category,
            f"fully_verified expected {expected_fully_verified!r}, got {payload.get('fully_verified')!r}",
        )


def location_path_contract(
    *,
    execution: tuple[str, ...] = ("test",),
    detected: tuple[str, ...] = (),
    colocated: tuple[str, ...] = (),
    inline: tuple[str, ...] = (),
) -> dict[str, list[str]]:
    return {
        "execution_test_locations": list(execution),
        "detected_test_locations": list(detected),
        "colocated_test_patterns": list(colocated),
        "inline_test_patterns": list(inline),
    }


def cleanup_fixture_link(project_root: Path, setup_name: str) -> None:
    link: Path | None = None
    sentinel: Path | None = None
    if setup_name == "junction_tests_location":
        link = project_root / "tests-junction"
        sentinel = project_root.parent / "junction-external-tests" / "sentinel.txt"
    elif setup_name == "contract_file_link":
        link = project_root / "test" / "test-change-contract.json"
        sentinel = project_root.parent / "external-contract-target" / "sentinel.txt"
    if link is None:
        return
    if sentinel is None or not sentinel.is_file():
        adapter_fail("boundary_location_decision", f"external sentinel disappeared before link cleanup: {sentinel}")
    remove_directory_link(link)
    if not sentinel.is_file():
        adapter_fail("boundary_location_decision", f"link cleanup traversed external target: {sentinel}")


def run_adapter_fixture(fixture: dict[str, Any]) -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-adapter.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        setup_name = str(fixture.get("setup") or "")
        setup = SETUP_FUNCTIONS.get(setup_name)
        if setup is None:
            adapter_fail("fixture_integrity", f"unknown setup {setup_name!r}")
        setup(project_root)
        try:
            before = tree_snapshot(project_root)
            completed = run_cli(fixture_command(project_root, fixture))
            after = tree_snapshot(project_root)
            if str(fixture.get("operation")) in READ_ONLY_OPERATIONS and before != after:
                before_set = set(before)
                after_set = set(after)
                adapter_fail(
                    "read_only_mutation",
                    f"read-only operation changed the project tree; added={sorted(after_set - before_set)!r} removed={sorted(before_set - after_set)!r}",
                )
            payload = parse_adapter_payload(completed)
            expected = fixture.get("expected") if isinstance(fixture.get("expected"), dict) else {}
            expected_exits = {int(item) for item in expected.get("exit_codes") or []}
            expected_statuses = {str(item) for item in expected.get("statuses") or []}
            expected_location_paths = expected.get("location_paths")
            if not isinstance(expected_location_paths, dict):
                adapter_fail("fixture_integrity", "expected.location_paths must be an object")
            required_location_entries: dict[str, list[dict[str, Any]]] = {}
            if expected.get("test_location_decision") in {"canonical", "confirmed"}:
                for entry in fixture.get("execution_test_locations") or []:
                    if not isinstance(entry, dict):
                        adapter_fail("fixture_integrity", "execution_test_locations entries must be objects")
                    kind = str(entry.get("kind") or "")
                    if kind == "colocated-pattern":
                        output_field = "colocated_test_patterns"
                    elif kind == "inline-pattern":
                        output_field = "inline_test_patterns"
                    else:
                        output_field = "execution_test_locations"
                    required_location_entries.setdefault(output_field, []).append(entry)
            if completed.returncode not in expected_exits:
                adapter_fail(
                    "boundary_location_decision",
                    f"exit expected one of {sorted(expected_exits)}, got {completed.returncode}; payload={payload!r}",
                )
            if str(payload.get("status")) not in expected_statuses:
                adapter_fail(
                    "boundary_location_decision",
                    f"status expected one of {sorted(expected_statuses)}, got {payload.get('status')!r}",
                )
            assert_adapter_output_contract(
                payload,
                expected_decision=str(expected.get("test_location_decision") or ""),
                expected_boundary=str(expected.get("boundary_status") or ""),
                expected_fully_verified=bool(expected.get("fully_verified")),
                expected_root_status=str(expected.get("test_root_status") or ""),
                expected_schema_version=str(expected.get("manifest_schema_version") or ""),
                expected_location_paths=expected_location_paths,
                required_location_entries=required_location_entries,
            )
        finally:
            cleanup_fixture_link(project_root, setup_name)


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
            initialize_test_root=True,
            policy_decision="allow",
            slice_type="test-complement",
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
            initialize_test_root=True,
            policy_decision="allow",
            slice_type="test-complement",
        ),
        expect_exit=0,
        expect_status="recorded",
        verify=waiver_case_fields,
    ),
    Case(
        name="record_fail_is_recorded_not_pass",
        command=lambda project: command_record(
            project,
            result="fail",
            command="pytest test/unit/login_test.py",
            initialize_test_root=True,
            policy_decision="allow",
            slice_type="test-complement",
        ),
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
            initialize_test_root=True,
            policy_decision="allow",
            slice_type="test-complement",
        ),
        expect_exit=0,
        expect_status="recorded",
        expect_fields={"case_result": "pass"},
    ),
)


def run_canonical_output_contract_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-canonical-output.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        create_full_legacy_manifest(project_root)
        before = tree_snapshot(project_root)
        completed = run_cli(
            command_check(
                project_root,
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
            )
        )
        after = tree_snapshot(project_root)
        if before != after:
            adapter_fail("read_only_mutation", "canonical check rewrote a complete legacy manifest tree")
        payload = parse_adapter_payload(completed)
        if completed.returncode != 0 or payload.get("status") != "cochange_present":
            adapter_fail("missing_output_contract", f"canonical pass candidate regressed: {payload!r}")
        assert_adapter_output_contract(
            payload,
            expected_decision="canonical",
            expected_boundary="inside",
            expected_fully_verified=False,
            expected_root_status="existing",
            expected_schema_version="1.0",
            expected_location_paths=location_path_contract(),
            category="missing_output_contract",
        )


def run_legacy_manifest_compat_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-legacy-manifest.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        create_full_legacy_manifest(project_root)
        before = tree_snapshot(project_root)
        completed = run_cli(
            command_check(
                project_root,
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
            )
        )
        if before != tree_snapshot(project_root):
            adapter_fail("read_only_mutation", "legacy 1.0 manifest compatibility check mutated the tree")
        payload = parse_adapter_payload(completed)
        if completed.returncode != 0 or payload.get("status") != "cochange_present":
            adapter_fail("missing_output_contract", f"legacy 1.0 canonical candidate did not pass: {payload!r}")
        assert_adapter_output_contract(
            payload,
            expected_decision="canonical",
            expected_boundary="inside",
            expected_fully_verified=False,
            expected_root_status="existing",
            expected_schema_version="1.0",
            expected_location_paths=location_path_contract(),
            category="missing_output_contract",
        )
        if payload.get("manifest_schema_version") != "1.0":
            adapter_fail(
                "missing_output_contract",
                f"legacy reader must report manifest schema 1.0, got {payload.get('manifest_schema_version')!r}",
            )


def run_read_only_missing_plan_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-plan-readonly.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        default_setup(project_root)
        before = tree_snapshot(project_root)
        completed = run_cli(command_plan(project_root, changed_files=["src/auth/login.py"]))
        after = tree_snapshot(project_root)
        if before != after:
            adapter_fail("read_only_mutation", "plan created or rewrote test-root content")
        payload = parse_adapter_payload(completed)
        assert_adapter_output_contract(
            payload,
            expected_decision="detected-only",
            expected_boundary="unresolved",
            expected_fully_verified=False,
            expected_root_status="missing",
            expected_schema_version="1.1",
            expected_location_paths=location_path_contract(),
            category="missing_output_contract",
        )
        if payload.get("test_root_status") != "missing":
            adapter_fail("missing_output_contract", "plan on missing root must report test_root_status=missing")


def run_read_only_missing_check_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-check-readonly.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        default_setup(project_root)
        before = tree_snapshot(project_root)
        completed = run_cli(command_check(project_root, changed_files=["README.md"], test_files=[]))
        after = tree_snapshot(project_root)
        if before != after:
            adapter_fail("read_only_mutation", "check created or rewrote test-root content")
        payload = parse_adapter_payload(completed)
        assert_adapter_output_contract(
            payload,
            expected_decision="detected-only",
            expected_boundary="unresolved",
            expected_fully_verified=False,
            expected_root_status="missing",
            expected_schema_version="1.1",
            expected_location_paths=location_path_contract(),
            category="missing_output_contract",
        )
        if payload.get("test_root_status") != "missing":
            adapter_fail("missing_output_contract", "check on missing root must report test_root_status=missing")


def run_init_without_policy_allow_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-init-blocked.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        default_setup(project_root)
        before = tree_snapshot(project_root)
        completed = run_cli(
            command_init(
                project_root,
                initialize_test_root=True,
                policy_decision="block",
                slice_type="small-task",
            )
        )
        after = tree_snapshot(project_root)
        if before != after:
            adapter_fail("read_only_mutation", "blocked initialization mutated the project tree")
        payload = parse_adapter_payload(completed)
        if completed.returncode != 2 or payload.get("status") != "blocked":
            adapter_fail("unsupported_cli_fields", f"init without Policy Decision allow must block: {payload!r}")
        assert_adapter_output_contract(
            payload,
            expected_decision="blocked",
            expected_boundary="inside",
            expected_fully_verified=False,
            expected_root_status="missing",
            expected_schema_version="1.1",
            expected_location_paths=location_path_contract(),
            category="unsupported_cli_fields",
        )
        if payload.get("test_root_status") != "missing":
            adapter_fail("unsupported_cli_fields", "blocked init must leave test_root_status=missing")


def run_authorized_init_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-init-allowed.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        default_setup(project_root)
        completed = run_cli(
            command_init(
                project_root,
                initialize_test_root=True,
                policy_decision="allow",
                slice_type="small-task",
            )
        )
        payload = parse_adapter_payload(completed)
        if completed.returncode != 0:
            adapter_fail("unsupported_cli_fields", f"authorized init failed: {payload!r}")
        assert_adapter_output_contract(
            payload,
            expected_decision="canonical",
            expected_boundary="inside",
            expected_fully_verified=False,
            expected_root_status="initialized",
            expected_schema_version="1.1",
            expected_location_paths=location_path_contract(),
            category="unsupported_cli_fields",
        )
        if payload.get("test_root_status") != "initialized":
            adapter_fail("unsupported_cli_fields", "authorized init must report test_root_status=initialized")
        required = [project_root / "test", project_root / "test" / "test-manifest.json"]
        if not all(path.exists() for path in required):
            adapter_fail("unsupported_cli_fields", f"authorized init missing canonical outputs: {required!r}")


def run_record_missing_root_without_init_authorization_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-record-unauthorized-init.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        default_setup(project_root)
        before = tree_snapshot(project_root)
        completed = run_cli(
            command_record(
                project_root,
                result="fail",
                command="pytest test/unit/login_test.py",
            )
        )
        after = tree_snapshot(project_root)
        if before != after:
            adapter_fail("unauthorized_initialization", "record without initialization authorization mutated the project tree")
        payload = parse_adapter_payload(completed)
        if completed.returncode != 2 or payload.get("status") != "blocked":
            adapter_fail("unauthorized_initialization", f"record without initialization authorization must block: {payload!r}")
        if payload.get("reason") != "initialize_test_root_flag_required":
            adapter_fail("unauthorized_initialization", f"unexpected missing authorization reason: {payload!r}")
        assert_adapter_output_contract(
            payload,
            expected_decision="blocked",
            expected_boundary="inside",
            expected_fully_verified=False,
            expected_root_status="missing",
            expected_schema_version="1.1",
            expected_location_paths=location_path_contract(),
            category="unauthorized_initialization",
        )


def run_publish_slice_init_blocked_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-init-publish-blocked.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        default_setup(project_root)
        before = tree_snapshot(project_root)
        completed = run_cli(
            command_init(
                project_root,
                initialize_test_root=True,
                policy_decision="allow",
                slice_type="publish",
            )
        )
        after = tree_snapshot(project_root)
        if before != after:
            adapter_fail("unauthorized_initialization", "publish slice initialized the canonical test root")
        payload = parse_adapter_payload(completed)
        if completed.returncode != 2 or payload.get("status") != "blocked":
            adapter_fail("unauthorized_initialization", f"publish slice initialization must block: {payload!r}")
        if payload.get("reason") != "test_root_initialization_not_authorized":
            adapter_fail("unauthorized_initialization", f"unexpected publish slice reason: {payload!r}")
        assert_adapter_output_contract(
            payload,
            expected_decision="blocked",
            expected_boundary="inside",
            expected_fully_verified=False,
            expected_root_status="missing",
            expected_schema_version="1.1",
            expected_location_paths=location_path_contract(),
            category="unauthorized_initialization",
        )


def run_manifest_path_type_conflict_zero_write_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-manifest-collision.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        default_setup(project_root)
        (project_root / "test" / "test-manifest.json").mkdir(parents=True)
        write_project_file(project_root, "test/unit/login_test.py", "def test_login_contract():\n    assert True\n")
        create_local_evidence(project_root)
        before = tree_snapshot(project_root)
        completed = run_cli(
            command_record(
                project_root,
                result="pass",
                command="pytest test/unit/login_test.py",
                evidence="codex_artifact/test-evidence/pass.txt",
                require_evidence_file_exists=True,
                require_test_file_exists=True,
            )
        )
        after = tree_snapshot(project_root)
        if before != after:
            adapter_fail("failed_record_mutation", "manifest path-type conflict mutated the project tree")
        payload = parse_adapter_payload(completed)
        if completed.returncode != 2 or payload.get("status") != "blocked":
            adapter_fail("failed_record_mutation", f"manifest path-type conflict must block: {payload!r}")
        if payload.get("reason") != "test_manifest_not_file":
            adapter_fail("failed_record_mutation", f"unexpected manifest collision reason: {payload!r}")
        assert_adapter_output_contract(
            payload,
            expected_decision="blocked",
            expected_boundary="inside",
            expected_fully_verified=False,
            expected_root_status="existing",
            expected_schema_version="1.1",
            expected_location_paths=location_path_contract(),
            category="missing_output_contract",
        )


def run_colocated_rust_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-rust-colocated.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        create_colocated_tests(project_root)
        rust_pattern = {
            "path": "src/*_test.rs",
            "kind": "colocated-pattern",
            "status": "confirmed",
            "source": "project-config",
            "confirmation_evidence": "Cargo.toml:[package]",
        }
        completed = run_cli(
            command_check(
                project_root,
                changed_files=["src/lib.rs", "src/lib_test.rs"],
                test_files=["src/lib_test.rs"],
                test_mapping=[
                    {
                        "source_file": "src/lib.rs",
                        "test_files": ["src/lib_test.rs"],
                        "case_type": "regression",
                    }
                ],
                execution_test_locations=[rust_pattern],
            )
        )
        payload = parse_adapter_payload(completed)
        if completed.returncode != 0 or payload.get("status") != "cochange_present":
            adapter_fail("boundary_location_decision", f"confirmed Rust colocated test did not pass: {payload!r}")
        assert_adapter_output_contract(
            payload,
            expected_decision="confirmed",
            expected_boundary="inside",
            expected_fully_verified=False,
            expected_root_status="missing",
            expected_schema_version="1.1",
            expected_location_paths=location_path_contract(colocated=("src/*_test.rs",)),
            required_location_entries={"colocated_test_patterns": [rust_pattern]},
        )


def run_inline_rust_dual_role_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-rust-inline.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        default_setup(project_root)
        write_project_file(
            project_root,
            "src/lib.rs",
            "pub fn value() -> i32 { 1 }\n\n#[test]\nfn value_is_one() { assert_eq!(value(), 1); }\n",
        )
        inline_pattern = {
            "path": "src/*.rs",
            "kind": "inline-pattern",
            "status": "confirmed",
            "source": "project-config",
            "confirmation_evidence": "Cargo.toml:[package]",
        }
        completed = run_cli(
            command_check(
                project_root,
                changed_files=["src/lib.rs"],
                test_files=["src/lib.rs"],
                test_mapping=[
                    {
                        "source_file": "src/lib.rs",
                        "test_files": ["src/lib.rs"],
                        "case_type": "regression",
                    }
                ],
                require_test_file_exists=True,
                execution_test_locations=[inline_pattern],
            )
        )
        payload = parse_adapter_payload(completed)
        if completed.returncode != 0 or payload.get("status") != "cochange_present":
            adapter_fail("inline_dual_role", f"confirmed inline Rust test did not satisfy co-change: {payload!r}")
        if payload.get("behavior_change_detected") is not True:
            adapter_fail("inline_dual_role", f"inline source lost its behavior role: {payload!r}")
        if payload.get("changed_code_files") != ["src/lib.rs"]:
            adapter_fail("inline_dual_role", f"inline source missing from changed_code_files: {payload!r}")
        if payload.get("actual_test_updates") != ["src/lib.rs"]:
            adapter_fail("inline_dual_role", f"inline source missing from actual_test_updates: {payload!r}")
        assert_adapter_output_contract(
            payload,
            expected_decision="confirmed",
            expected_boundary="inside",
            expected_fully_verified=False,
            expected_root_status="missing",
            expected_schema_version="1.1",
            expected_location_paths=location_path_contract(inline=("src/*.rs",)),
            required_location_entries={"inline_test_patterns": [inline_pattern]},
        )


def run_non_test_resemblance_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-name-resemblance.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        create_full_legacy_manifest(project_root)
        write_project_file(project_root, "src/test_login_helper.py", "def helper():\n    return True\n")
        completed = run_cli(
            command_check(project_root, changed_files=["src/test_login_helper.py"], test_files=[])
        )
        payload = parse_adapter_payload(completed)
        if payload.get("actual_test_updates") != []:
            adapter_fail("boundary_location_decision", "source name resemblance was misclassified as a test update")
        if completed.returncode != 1 or payload.get("status") != "fail":
            adapter_fail("boundary_location_decision", f"non-test source must remain rejected: {payload!r}")
        assert_adapter_output_contract(
            payload,
            expected_decision="detected-only",
            expected_boundary="inside",
            expected_fully_verified=False,
            expected_root_status="existing",
            expected_schema_version="1.0",
            expected_location_paths=location_path_contract(),
        )


def run_valid_record_verification_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-record-verified.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        create_full_legacy_manifest(project_root)
        create_local_evidence(project_root)
        completed = run_cli(
            command_record(
                project_root,
                result="pass",
                command="pytest test/unit/login_test.py",
                evidence="codex_artifact/test-evidence/pass.txt",
                require_evidence_file_exists=True,
                require_test_file_exists=True,
                execution_test_locations=[
                    {"path": "test", "kind": "directory", "status": "canonical", "source": "fixed-policy"}
                ],
            )
        )
        payload = parse_adapter_payload(completed)
        if completed.returncode != 0 or payload.get("status") != "recorded":
            adapter_fail("unsupported_cli_fields", f"valid record/check evidence did not record: {payload!r}")
        assert_adapter_output_contract(
            payload,
            expected_decision="canonical",
            expected_boundary="inside",
            expected_fully_verified=True,
            expected_root_status="existing",
            expected_schema_version="1.0",
            expected_location_paths=location_path_contract(),
            required_location_entries={
                "execution_test_locations": [
                    {"path": "test", "kind": "directory", "status": "canonical", "source": "fixed-policy"}
                ]
            },
            category="missing_output_contract",
        )


def run_non_behavior_record_not_fully_verified_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-record-doc-source.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        create_full_legacy_manifest(project_root)
        create_local_evidence(project_root)
        completed = run_cli(
            command_record(
                project_root,
                result="pass",
                command="pytest test/unit/login_test.py",
                evidence="codex_artifact/test-evidence/pass.txt",
                require_evidence_file_exists=True,
                require_test_file_exists=True,
                source_files=["README.md"],
            )
        )
        payload = parse_adapter_payload(completed)
        if completed.returncode != 0 or payload.get("status") != "recorded":
            adapter_fail("invalid_fully_verified", f"docs-only source record should remain recordable: {payload!r}")
        if payload.get("fully_verified") is not False:
            adapter_fail("invalid_fully_verified", f"docs-only source must not be fully verified: {payload!r}")
        if payload.get("case", {}).get("fully_verified") is not False:
            adapter_fail("invalid_fully_verified", f"case incorrectly marked fully verified: {payload!r}")


def run_manifest_write_failure_contract_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-record-write-failure.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        create_full_legacy_manifest(project_root)
        create_local_evidence(project_root)
        manifest_path = project_root / "test" / "test-manifest.json"
        before = tree_snapshot(project_root)
        record_args = command_record(
            project_root,
            result="pass",
            command="pytest test/unit/login_test.py",
            evidence="codex_artifact/test-evidence/pass.txt",
            require_evidence_file_exists=True,
            require_test_file_exists=True,
        )
        record_args.extend(["--format", "json"])
        namespace = runpy.run_path(str(OPTIMIZE_TEST))
        cli_main = namespace["main"]
        original_write_text = Path.write_text

        def fail_manifest_write(path: Path, *args: Any, **kwargs: Any) -> int:
            if path.resolve(strict=False) == manifest_path.resolve(strict=False):
                raise PermissionError("injected manifest write denial")
            return original_write_text(path, *args, **kwargs)

        stdout = io.StringIO()
        try:
            with mock.patch.object(Path, "write_text", fail_manifest_write):
                with redirect_stdout(stdout):
                    returncode = int(cli_main(record_args))
        except OSError as exc:
            adapter_fail("filesystem_error_contract", f"manifest write error escaped CLI boundary: {type(exc).__name__}: {exc}")
        after = tree_snapshot(project_root)
        if before != after:
            adapter_fail("failed_record_mutation", "failed manifest write mutated the project tree")
        completed = subprocess.CompletedProcess(record_args, returncode, stdout.getvalue(), "")
        payload = parse_adapter_payload(completed)
        if returncode != 2 or payload.get("status") != "blocked":
            adapter_fail("filesystem_error_contract", f"manifest write failure must block: {payload!r}")
        if payload.get("reason") != "test_manifest_write_failed":
            adapter_fail("filesystem_error_contract", f"unexpected manifest write reason: {payload!r}")
        assert_adapter_output_contract(
            payload,
            expected_decision="blocked",
            expected_boundary="inside",
            expected_fully_verified=False,
            expected_root_status="existing",
            expected_schema_version="1.0",
            expected_location_paths=location_path_contract(),
            category="filesystem_error_contract",
        )


def run_behavior_source_link_boundary_case() -> None:
    with tempfile.TemporaryDirectory(prefix="wuyong-optimize-test-source-boundary.") as tmp_dir:
        project_root = Path(tmp_dir) / "sample-project"
        create_full_legacy_manifest(project_root)
        external_source = project_root.parent / "external-source"
        external_source.mkdir(parents=True, exist_ok=True)
        sentinel = external_source / "sentinel.txt"
        sentinel.write_text("outside source must survive link cleanup\n", encoding="utf-8")
        (external_source / "feature.py").write_text("def feature(): return 1\n", encoding="utf-8")
        link = project_root / "src-linked"
        create_directory_link(link, external_source)
        try:
            before = tree_snapshot(project_root)
            operations = (
                ("plan", command_plan(project_root, changed_files=["src-linked/feature.py"])),
                (
                    "check",
                    command_check(
                        project_root,
                        changed_files=["src-linked/feature.py"],
                        test_files=["test/unit/login_test.py"],
                        test_mapping=[
                            {
                                "source_file": "src-linked/feature.py",
                                "test_files": ["test/unit/login_test.py"],
                                "case_type": "regression",
                            }
                        ],
                    ),
                ),
            )
            for operation, args in operations:
                completed = run_cli(args)
                if before != tree_snapshot(project_root):
                    adapter_fail("read_only_mutation", f"{operation} mutated the project tree")
                payload = parse_adapter_payload(completed)
                if completed.returncode != 2 or payload.get("status") != "blocked":
                    adapter_fail(
                        "behavior_source_boundary",
                        f"{operation} must block a behavior source link outside root: rc={completed.returncode} payload={payload!r}",
                    )
                assert_adapter_output_contract(
                    payload,
                    expected_decision="blocked",
                    expected_boundary="outside",
                    expected_fully_verified=False,
                    expected_root_status="existing",
                    expected_schema_version="1.0",
                    expected_location_paths=location_path_contract(),
                    category="behavior_source_boundary",
                )
        finally:
            remove_directory_link(link)
            if not sentinel.is_file():
                adapter_fail("behavior_source_boundary", "link cleanup traversed the external source target")


SUPPLEMENTAL_ADAPTER_CASES: tuple[tuple[str, Callable[[], None]], ...] = (
    ("canonical_output_contract", run_canonical_output_contract_case),
    ("legacy_manifest_1_0_compatibility", run_legacy_manifest_compat_case),
    ("plan_missing_root_read_only", run_read_only_missing_plan_case),
    ("check_missing_root_read_only", run_read_only_missing_check_case),
    ("init_without_policy_allow", run_init_without_policy_allow_case),
    ("authorized_behavior_init", run_authorized_init_case),
    ("record_missing_root_without_init_authorization", run_record_missing_root_without_init_authorization_case),
    ("publish_slice_init_blocked", run_publish_slice_init_blocked_case),
    ("manifest_path_type_conflict_zero_write", run_manifest_path_type_conflict_zero_write_case),
    ("confirmed_colocated_rust", run_colocated_rust_case),
    ("confirmed_inline_rust_dual_role", run_inline_rust_dual_role_case),
    ("non_test_name_resemblance", run_non_test_resemblance_case),
    ("valid_record_sets_fully_verified", run_valid_record_verification_case),
    ("non_behavior_record_not_fully_verified", run_non_behavior_record_not_fully_verified_case),
    ("manifest_write_failure_contract", run_manifest_write_failure_contract_case),
    ("behavior_source_link_outside_root", run_behavior_source_link_boundary_case),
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
    adapter_failures: list[tuple[str, str, str]] = []
    for case in CASES:
        try:
            run_case(case)
        except Exception as exc:  # noqa: BLE001 - selftest summary boundary.
            failures.append(f"{case.name}: {exc}")
    try:
        fixtures = load_adapter_fixtures()
    except AdapterContractFailure as exc:
        adapter_failures.append(("fixture_registry", exc.category, str(exc)))
        fixtures = []
    for fixture in fixtures:
        case_id = str(fixture.get("case_id") or "unknown-fixture")
        try:
            run_adapter_fixture(fixture)
        except AdapterContractFailure as exc:
            adapter_failures.append((case_id, exc.category, str(exc)))
        except Exception as exc:  # noqa: BLE001 - preserve unexpected RED separately.
            adapter_failures.append((case_id, "unexpected_harness_error", f"{type(exc).__name__}: {exc}"))
    for name, runner in SUPPLEMENTAL_ADAPTER_CASES:
        try:
            runner()
        except AdapterContractFailure as exc:
            adapter_failures.append((name, exc.category, str(exc)))
        except Exception as exc:  # noqa: BLE001 - preserve unexpected RED separately.
            adapter_failures.append((name, "unexpected_harness_error", f"{type(exc).__name__}: {exc}"))
    if failures or adapter_failures:
        print("FAIL wuyong-optimize-test gate table selftest", file=sys.stderr)
        for failure in failures:
            print(f"- {failure}", file=sys.stderr)
        for case_id, category, message in adapter_failures:
            print(f"- [{category}] {case_id}: {message}", file=sys.stderr)
        category_counts = Counter(category for _, category, _ in adapter_failures)
        print(
            "Task 8 RED category counts: " + json.dumps(dict(sorted(category_counts.items())), sort_keys=True),
            file=sys.stderr,
        )
        return 1
    total = len(CASES) + len(ADAPTER_FIXTURE_NAMES) + len(SUPPLEMENTAL_ADAPTER_CASES)
    print(f"PASS wuyong-optimize-test gate table selftest ({total} cases)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
