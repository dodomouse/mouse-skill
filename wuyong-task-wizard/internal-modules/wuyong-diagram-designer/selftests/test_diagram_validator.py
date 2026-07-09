#!/usr/bin/env python3
"""Selftests for DiagramSpec validation."""

from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path


MODULE_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = MODULE_ROOT / "scripts"
FIXTURE_DIR = MODULE_ROOT / "selftests" / "fixtures"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import render_diagram  # noqa: E402
import validate_diagram  # noqa: E402


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def load(name: str = "approval-flow.diagram.json") -> dict:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def expect_fail(spec: dict, contains: str) -> None:
    report = validate_diagram.validate_spec(spec)
    assert_true(report["final_decision"] == "fail", f"expected failure containing {contains}")
    joined = "\n".join(report["errors"])
    assert_true(contains in joined, f"missing error {contains!r}; got {joined}")


def test_valid_fixtures() -> None:
    for fixture in sorted(FIXTURE_DIR.glob("*.diagram.json")):
        report = validate_diagram.validate_spec(validate_diagram.read_spec(fixture))
        assert_true(report["final_decision"] == "pass", f"{fixture.name}: {report['errors']}")
        assert_true(report["dangling_edge_count"] == 0, f"{fixture.name}: dangling edge")
        if "approval-flow" in fixture.name or "branch-routing" in fixture.name:
            assert_true(report["branch_validation_status"] == "pass", f"{fixture.name}: branch validation")


def test_duplicate_node_id() -> None:
    spec = load()
    spec["nodes"].append(copy.deepcopy(spec["nodes"][0]))
    expect_fail(spec, "duplicate node id")


def test_duplicate_edge_id() -> None:
    spec = load()
    spec["edges"].append(copy.deepcopy(spec["edges"][0]))
    expect_fail(spec, "duplicate edge id")


def test_dangling_edge() -> None:
    spec = load()
    spec["edges"][0]["target"] = "missing-node"
    expect_fail(spec, "dangling edge")


def test_missing_ports() -> None:
    spec = load()
    spec["edges"][0]["source_port"] = "missing-port"
    expect_fail(spec, "source_port does not exist")
    spec = load()
    spec["edges"][0]["target_port"] = "missing-port"
    expect_fail(spec, "target_port does not exist")


def test_binary_decision_missing_yes_no_and_duplicate_no() -> None:
    spec = load("branch-routing-regression.diagram.json")
    spec["edges"] = [edge for edge in spec["edges"] if edge["branch_role"] != "yes"]
    expect_fail(spec, "exactly one YES/TRUE")
    spec = load("branch-routing-regression.diagram.json")
    spec["edges"] = [edge for edge in spec["edges"] if edge["branch_role"] != "no"]
    expect_fail(spec, "exactly one NO/FALSE")
    spec = load("branch-routing-regression.diagram.json")
    duplicate = copy.deepcopy(spec["edges"][1])
    duplicate["id"] = "edge-condition-no-2"
    spec["edges"].append(duplicate)
    expect_fail(spec, "exactly one NO/FALSE")


def test_branch_label_binding() -> None:
    spec = load("branch-routing-regression.diagram.json")
    spec["edges"][1]["label"] = "YES"
    expect_fail(spec, "does not match label")
    spec = load("branch-routing-regression.diagram.json")
    spec["nodes"].append({"id": "floating-no", "type": "note", "text": "NO", "x": 20, "y": 20, "width": 80, "height": 40})
    expect_fail(spec, "floating branch label")


def test_waypoints_svg_and_overflow() -> None:
    spec = load("branch-routing-regression.diagram.json")
    report = validate_diagram.validate_spec(spec)
    assert_true(report["final_decision"] == "pass", f"manual waypoints should pass: {report['errors']}")
    svg = render_diagram.render_svg(spec)
    with tempfile.TemporaryDirectory() as tmp_dir:
        svg_path = Path(tmp_dir) / "diagram.svg"
        svg_path.write_text(svg, encoding="utf-8")
        report = validate_diagram.validate_spec(spec, svg_path=svg_path)
        assert_true(report["svg_xml_status"] == "pass", f"svg validation failed: {report['errors']}")
    spec["nodes"][0]["text"] = "A very long text " * 20
    report = validate_diagram.validate_spec(spec)
    assert_true(report["overflow_warning_count"] > 0, "overflow warning missing")


def main() -> int:
    test_valid_fixtures()
    test_duplicate_node_id()
    test_duplicate_edge_id()
    test_dangling_edge()
    test_missing_ports()
    test_binary_decision_missing_yes_no_and_duplicate_no()
    test_branch_label_binding()
    test_waypoints_svg_and_overflow()
    print("PASS test_diagram_validator")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
