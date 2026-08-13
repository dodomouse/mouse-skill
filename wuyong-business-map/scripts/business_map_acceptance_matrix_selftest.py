#!/usr/bin/env python3
"""Execute and validate the machine-readable A-AS acceptance-to-case mapping."""

from __future__ import annotations

import json
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import runpy
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
REPO_ROOT = SKILL_ROOT.parent
MATRIX = SKILL_ROOT / "selftests/acceptance-requirements.json"
EXPECTED_REQUIREMENT_IDS = [*list("ABCDEFGHIJKLMNOPQRSTUVWXYZ"), *[f"A{letter}" for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]]
SUITES = {
    "lifecycle": HERE / "business_map_lifecycle_selftest.py",
    "context-projection": HERE / "business_context_projection_selftest.py",
    "context-governance": REPO_ROOT / "scripts/run_context_governance_selftest.py",
    "cli-e2e": HERE / "business_map_cli_e2e_selftest.py",
    "hardening": HERE / "business_knowledge_hardening_selftest.py",
    "wizard-accumulation": HERE / "development_knowledge_accumulation_selftest.py",
}


def execute_suite(path: Path) -> set[str]:
    stdout = StringIO()
    stderr = StringIO()
    inserted = str(path.parent)
    sys.path.insert(0, inserted)
    try:
        namespace = runpy.run_path(str(path), run_name=f"__acceptance_{path.stem}__")
        with redirect_stdout(stdout), redirect_stderr(stderr):
            observed_exit = namespace["main"]()
    finally:
        sys.path.remove(inserted)
    assert observed_exit == 0, (
        f"acceptance dependency failed: {path.relative_to(REPO_ROOT)}\n"
        f"stdout:\n{stdout.getvalue()}\nstderr:\n{stderr.getvalue()}"
    )
    result: dict[str, Any] = json.loads(stdout.getvalue())
    assert str(result.get("status", "")).lower() in {"pass", "passed"}, result
    cases = result.get("cases", result.get("checks"))
    assert isinstance(cases, list) and all(isinstance(item, str) for item in cases), result
    return set(cases)


def main() -> int:
    matrix = json.loads(MATRIX.read_text(encoding="utf-8"))
    assert matrix.get("schema_version") == "wuyong-business-map/acceptance-requirements/v1"
    requirements = matrix.get("requirements")
    assert isinstance(requirements, list)
    assert [item.get("id") for item in requirements] == EXPECTED_REQUIREMENT_IDS

    observed = {name: execute_suite(path) for name, path in SUITES.items()}
    mapped_cases: set[tuple[str, str]] = set()
    for requirement in requirements:
        assert isinstance(requirement.get("requirement"), str) and requirement["requirement"].strip()
        mappings = requirement.get("cases")
        assert isinstance(mappings, list) and mappings
        for mapping in mappings:
            suite = mapping.get("suite")
            case = mapping.get("case")
            assert suite in observed, f"{requirement['id']}: unknown suite {suite!r}"
            assert isinstance(case, str) and case in observed[suite], (
                f"{requirement['id']}: missing executed case {suite}:{case}"
            )
            mapped_cases.add((suite, case))

    print(json.dumps({
        "status": "passed",
        "requirements": [item["id"] for item in requirements],
        "mapped_case_count": len(mapped_cases),
        "executed_suites": sorted(SUITES),
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
