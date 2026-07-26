#!/usr/bin/env python3
"""Table-driven regression tests for the Wizard Test Evidence helper."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


TOOL = Path(__file__).with_name("test_evidence.py")


def packed(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def write(root: Path, relative: str, text: str = "# fixture\n") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def run(*args: str) -> tuple[int, dict[str, Any]]:
    completed = subprocess.run(
        [sys.executable, str(TOOL), *args, "--format", "json"],
        text=True,
        capture_output=True,
        check=False,
    )
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(
            f"non-JSON output\nexit={completed.returncode}\n"
            f"stdout={completed.stdout}\nstderr={completed.stderr}"
        ) from exc
    return completed.returncode, payload


def sample(root: Path) -> None:
    write(root, "README.md", "# sample\n")
    write(root, "src/core.py", "def core():\n    return 1\n")


def case_native_layouts(root: Path) -> None:
    sample(root)
    fixtures = {
        "test/test_basic.py": "def test_basic(): assert True\n",
        "tests/test_api.py": "def test_api(): assert True\n",
        "src/test/java/ThingTest.java": "final class ThingTest {}\n",
        "src/test/kotlin/ThingTest.kt": "class ThingTest\n",
        "web/button.spec.ts": "test('button', () => {});\n",
        "web/menu.test.ts": "test('menu', () => {});\n",
        "web/link.spec.js": "test('link', () => {});\n",
        "test_root_feature.py": "def test_root_feature(): assert True\n",
        "pkg/unit_test.go": "package pkg\n",
        "src/lib.rs": "#[cfg(test)] mod tests { #[test] fn one() {} }\n",
        "CMakeLists.txt": "enable_testing()\nadd_test(NAME cpp_smoke COMMAND cpp_smoke)\n",
        "Widget.Tests/Widget.Tests.csproj": "<Project />\n",
        "OddProject/OddProject.csproj": (
            "<Project><PropertyGroup><IsTestProject>true</IsTestProject>"
            "</PropertyGroup></Project>\n"
        ),
        "OddProject/FeatureTests.cs": "class FeatureTests {}\n",
        "OddProject/README.md": "# not a test\n",
        "pyproject.toml": "[tool.pytest.ini_options]\n",
    }
    for relative, text in fixtures.items():
        write(root, relative, text)
    code, payload = run("discover", "--implementation-root", str(root))
    assert code == 0, payload
    ids = {item["id"] for item in payload["test_references"]}
    required = {
        "test/test_basic.py",
        "tests/test_api.py",
        "src/test/java/ThingTest.java",
        "src/test/kotlin/ThingTest.kt",
        "web/button.spec.ts",
        "web/menu.test.ts",
        "web/link.spec.js",
        "test_root_feature.py",
        "pkg/unit_test.go",
        "rust-inline:src/lib.rs",
        "cmake-target:cpp_smoke",
        "dotnet-project:Widget.Tests/Widget.Tests.csproj",
        "dotnet-project:OddProject/OddProject.csproj",
        "OddProject/FeatureTests.cs",
    }
    assert required <= ids, sorted(required - ids)
    assert "OddProject/README.md" not in ids
    runners = {item["runner"] for item in payload["runner_hints"]}
    assert {"ctest", "dotnet", "pytest"} <= runners, runners
    assert "pyproject.toml" in payload["project_test_configs"]
    assert payload["mutated_files"] == []


def case_root_dotnet_test_project_ambiguity(root: Path) -> None:
    write(
        root,
        "RootTests.csproj",
        (
            "<Project><PropertyGroup><IsTestProject>true</IsTestProject>"
            "</PropertyGroup></Project>\n"
        ),
    )
    write(root, "FeatureTests.cs", "class FeatureTests {}\n")
    write(root, "README.md", "# project docs\n")
    write(root, "docs/guide.md", "# guide\n")
    code, payload = run("discover", "--implementation-root", str(root))
    assert code == 0, payload
    ids = {item["id"] for item in payload["test_references"]}
    assert "FeatureTests.cs" in ids, ids
    assert "README.md" not in ids
    assert "docs/guide.md" not in ids

    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(["README.md", "docs/guide.md"]),
    )
    assert code == 0, payload
    assert set(payload["classifications"].values()) == {"not-applicable"}
    assert payload["coverage_status"] == "not-applicable"
    assert payload["result"] == "not-applicable"
    assert payload["result"] != "pass"
    assert payload["fully_verified"] is False
    assert payload["task_completed"] is False

    write(root, "Product.csproj", "<Project />\n")
    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(["FeatureTests.cs"]),
    )
    assert code == 1, payload
    assert payload["classifications"]["FeatureTests.cs"] == "behavior"
    assert payload["actual_test_updates"] == []
    assert "missing_test_cochange" in payload["gaps"]


def evidence_inputs() -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    changed = ["src/core.py", "tests/test_core.py"]
    mapping = [
        {
            "source_file": "src/core.py",
            "test_refs": ["tests/test_core.py"],
            "case_type": "behavior",
            "acceptance": ["core returns a value"],
            "verification_ids": ["core-test"],
        }
    ]
    verification = [
        {
            "id": "core-test",
            "command": "pytest tests/test_core.py",
            "exit_code": 0,
            "evidence": "host-command-result:core-test-001",
            "source": "host",
        }
    ]
    return changed, mapping, verification


def case_recorded_evidence_never_completes(root: Path) -> None:
    sample(root)
    write(root, "tests/test_core.py", "def test_core(): assert True\n")
    changed, mapping, verification = evidence_inputs()
    code, payload = run(
        "record",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(changed),
        "--source-test-mapping-json",
        packed(mapping),
        "--verification-json",
        packed(verification),
    )
    assert code == 1, payload
    assert payload["coverage_status"] == "mapped"
    assert payload["verification_status"] == "recorded"
    assert payload["result"] == "unverified"
    assert payload["fully_verified"] is False
    assert payload["task_completed"] is False
    assert payload["completion_authority"] == "Verification Gate"
    assert payload["evidence_trust"] == "reference-only-not-verified"
    assert "verification_gate_required" in payload["gaps"]


def case_forged_or_failed_evidence_cannot_pass(root: Path) -> None:
    sample(root)
    write(root, "tests/test_core.py")
    changed, mapping, verification = evidence_inputs()
    verification[0].update(
        {
            "command": "definitely-not-executed --acceptance-unrelated",
            "evidence": "host-command-result:made-up",
        }
    )
    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(changed),
        "--source-test-mapping-json",
        packed(mapping),
        "--verification-json",
        packed(verification),
    )
    assert code != 0
    assert payload["result"] != "pass"
    assert payload["fully_verified"] is False

    verification[0]["exit_code"] = 1
    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(changed),
        "--source-test-mapping-json",
        packed(mapping),
        "--verification-json",
        packed(verification),
    )
    assert code == 1
    assert payload["verification_status"] == "failed"
    assert payload["result"] == "partial"

    verification[0].update(
        {
            "exit_code": 0,
            "source": "worker",
            "evidence": "worker-result:self-reported",
        }
    )
    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(changed),
        "--source-test-mapping-json",
        packed(mapping),
        "--verification-json",
        packed(verification),
    )
    assert code == 2
    assert payload["result"] == "blocked"
    assert payload["reason"] == "untrusted_verification_source"


def case_mapping_risk_and_waiver(root: Path) -> None:
    sample(root)
    write(root, "src/auth/login.py", "def login(): return False\n")
    write(root, "tests/test_login.py", "def test_invalid_login(): assert True\n")
    mapping = [
        {
            "source_file": "src/auth/login.py",
            "test_refs": ["tests/test_login.py"],
            "case_type": "behavior",
        }
    ]
    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(["src/auth/login.py", "tests/test_login.py"]),
        "--source-test-mapping-json",
        packed(mapping),
        "--slice-type",
        "bugfix",
    )
    assert code == 1
    assert {
        "missing_acceptance_mapping",
        "missing_negative_case",
        "missing_regression_case",
    } <= set(payload["gaps"])

    complete_risk_mapping = [
        {
            "source_file": "src/auth/login.py",
            "test_refs": ["tests/test_login.py"],
            "case_type": "behavior",
            "acceptance": ["valid login behavior remains covered"],
        },
        {
            "source_file": "src/auth/login.py",
            "test_refs": ["tests/test_login.py"],
            "case_type": "regression-negative",
            "acceptance": ["reject invalid login"],
        },
    ]
    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(["src/auth/login.py", "tests/test_login.py"]),
        "--source-test-mapping-json",
        packed(complete_risk_mapping),
        "--slice-type",
        "bugfix",
    )
    assert code == 1
    assert payload["coverage_status"] == "mapped"
    assert "missing_regression_case" not in payload["gaps"]
    assert "missing_negative_case" not in payload["gaps"]

    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(["src/auth/login.py"]),
        "--waiver-json",
        packed({"scope": ["src/auth/login.py"], "reason": "", "user_confirmed": False}),
    )
    assert code == 2
    assert payload["result"] == "blocked"

    waiver = {
        "scope": ["src/auth/login.py"],
        "reason": "用户明确接受本次缺少自动化回归的范围",
        "user_confirmed": True,
    }
    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(["src/auth/login.py"]),
        "--waiver-json",
        packed(waiver),
    )
    assert code == 1
    assert payload["result"] == "unverified"
    assert payload["waiver_status"] == "recorded"
    assert payload["waiver_trust"] == "caller-asserted-not-authenticated"
    assert payload["fully_verified"] is False


def case_missing_mapping_boundaries_and_no_writes(root: Path) -> None:
    sample(root)
    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(["src/core.py"]),
    )
    assert code == 1
    assert payload["result"] == "partial"
    assert "missing_test_cochange" in payload["gaps"]
    assert not (root / "test").exists()
    assert payload["mutated_files"] == []

    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(["../escape.py"]),
    )
    assert code == 2
    assert payload["result"] == "blocked"


def case_special_references_and_docs(root: Path) -> None:
    sample(root)
    write(root, "src/lib.rs", "pub fn one() -> i32 { 1 }\n#[test] fn one_is_one() {}\n")
    write(root, "CMakeLists.txt", "add_test(NAME cpp_unit COMMAND cpp_unit)\n")
    write(root, "Native.Tests/Native.Tests.csproj", "<Project />\n")
    mapping = [
        {
            "source_file": "src/lib.rs",
            "test_refs": ["rust-inline:src/lib.rs"],
            "case_type": "regression",
            "acceptance": ["one returns one"],
        }
    ]
    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(["src/lib.rs", "CMakeLists.txt", "Native.Tests/Native.Tests.csproj"]),
        "--source-test-mapping-json",
        packed(mapping),
    )
    assert code == 1
    ids = {item["id"] for item in payload["actual_test_updates"]}
    assert {
        "rust-inline:src/lib.rs",
        "cmake-target:cpp_unit",
        "dotnet-project:Native.Tests/Native.Tests.csproj",
    } <= ids

    write(root, "docs/usage.md", "# usage\n")
    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(["README.md", "docs/usage.md"]),
    )
    assert code == 0
    assert payload["status"] == "not-applicable"
    assert payload["coverage_status"] == "not-applicable"
    assert payload["result"] == "not-applicable"
    assert payload["result"] != "pass"
    assert payload["fully_verified"] is False
    assert payload["task_completed"] is False


def case_unknown_ui_and_waiver_scope(root: Path) -> None:
    sample(root)
    write(root, "templates/editor.html", "<button>Save</button>\n")
    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(["templates/editor.html"]),
    )
    assert code == 1
    assert payload["result"] == "partial"
    assert payload["classifications"]["templates/editor.html"] == "behavior"
    assert "missing_test_cochange" in payload["gaps"]

    write(root, "frontend/package.json", "{}\n")
    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(["frontend/package.json"]),
        "--waiver-json",
        packed(
            {
                "scope": ["README.md"],
                "reason": "scope deliberately does not cover package.json",
                "user_confirmed": True,
            }
        ),
    )
    assert code == 2
    assert payload["result"] == "blocked"
    assert payload["reason"] == "invalid_test_waiver"
    assert "missing_waived_scope" in payload["gaps"]


def case_test_only_and_cmake_config_require_verification(root: Path) -> None:
    sample(root)
    write(root, "test/test_core.py", "def test_core(): assert True\n")
    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(["test/test_core.py"]),
    )
    assert code == 1
    assert payload["result"] == "unverified"
    assert payload["verification_status"] == "unverified"
    assert payload["fully_verified"] is False

    write(root, "CMakeLists.txt", "enable_testing()\n")
    code, payload = run(
        "check",
        "--implementation-root",
        str(root),
        "--changed-files-json",
        packed(["CMakeLists.txt"]),
    )
    assert code == 1
    assert payload["result"] == "unverified"
    assert payload["coverage_status"] == "test-only"
    assert payload["fully_verified"] is False


def main() -> int:
    cases = (
        case_native_layouts,
        case_root_dotnet_test_project_ambiguity,
        case_recorded_evidence_never_completes,
        case_forged_or_failed_evidence_cannot_pass,
        case_mapping_risk_and_waiver,
        case_missing_mapping_boundaries_and_no_writes,
        case_special_references_and_docs,
        case_unknown_ui_and_waiver_scope,
        case_test_only_and_cmake_config_require_verification,
    )
    failures: list[str] = []
    for case in cases:
        try:
            with tempfile.TemporaryDirectory(prefix="wizard-test-evidence.") as temporary:
                case(Path(temporary))
        except Exception as exc:  # noqa: BLE001 - aggregate independent cases.
            failures.append(f"{case.__name__}: {type(exc).__name__}: {exc}")
    if failures:
        print("FAIL Wizard internal Test Evidence selftest", file=sys.stderr)
        for failure in failures:
            print(f"- {failure}", file=sys.stderr)
        return 1
    print(f"PASS Wizard internal Test Evidence selftest ({len(cases)} cases)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
