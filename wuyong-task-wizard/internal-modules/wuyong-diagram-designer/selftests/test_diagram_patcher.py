#!/usr/bin/env python3
"""Selftests for DiagramSpec patch operations."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


MODULE_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = MODULE_ROOT / "scripts"
FIXTURE_DIR = MODULE_ROOT / "selftests" / "fixtures"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import patch_diagram  # noqa: E402
import validate_diagram  # noqa: E402


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def load() -> dict:
    return json.loads((FIXTURE_DIR / "branch-routing-regression.diagram.json").read_text(encoding="utf-8"))


def node_positions(spec: dict) -> dict[str, tuple[object, object]]:
    return {node["id"]: (node.get("x"), node.get("y")) for node in spec["nodes"]}


def edge_by_id(spec: dict, edge_id: str) -> dict:
    for edge in spec["edges"]:
        if edge["id"] == edge_id:
            return edge
    raise AssertionError(edge_id)


def test_patch_only_target_edge() -> None:
    spec = load()
    before_positions = node_positions(spec)
    before_yes = dict(edge_by_id(spec, "edge-condition-yes"))
    patched, summary = patch_diagram.apply_patch(
        spec,
        {
            "operations": [
                {
                    "op": "update_edge",
                    "id": "edge-condition-no",
                    "source_port": "right",
                    "target": "exception-flow",
                    "target_port": "left",
                    "branch_role": "no",
                    "label": "NO",
                    "waypoints": [{"x": 585, "y": 190}, {"x": 585, "y": 190}]
                }
            ]
        },
    )
    assert_true(summary[0]["changed"], "patch summary should mark change")
    assert_true(node_positions(patched) == before_positions, "unrelated node positions changed")
    assert_true(edge_by_id(patched, "edge-condition-yes") == before_yes, "YES edge changed while patching NO edge")
    report = validate_diagram.validate_spec(patched)
    assert_true(report["final_decision"] == "pass", f"patched spec did not validate: {report['errors']}")


def test_cli_patch_and_validation(tmp: Path) -> None:
    spec_path = tmp / "input.diagram.json"
    patch_path = tmp / "patch.json"
    out_path = tmp / "output.diagram.json"
    summary_path = tmp / "summary.json"
    spec_path.write_text(json.dumps(load(), ensure_ascii=False), encoding="utf-8")
    patch_path.write_text(
        json.dumps(
            {
                "operations": [
                    {"op": "update_label", "id": "edge-condition-no", "label": "NO"},
                    {"op": "update_footer", "text": "Patched footer"}
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_DIR / "patch_diagram.py"),
            "--spec",
            str(spec_path),
            "--patch",
            str(patch_path),
            "--output",
            str(out_path),
            "--summary-output",
            str(summary_path),
            "--validate",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert_true(result.returncode == 0, result.stderr + result.stdout)
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert_true(summary["status"] == "pass", "patch summary status not pass")
    patched = json.loads(out_path.read_text(encoding="utf-8"))
    assert_true(patched["footer"]["text"] == "Patched footer", "footer patch missing")


def test_patch_rejects_invalid_result() -> None:
    spec = load()
    try:
        patch_diagram.apply_patch(
            spec,
            {"operations": [{"op": "update_edge", "id": "edge-condition-no", "branch_role": "no", "label": "YES"}]},
        )
    except Exception:
        raise AssertionError("apply_patch should allow structural edit before validation")
    patched, _ = patch_diagram.apply_patch(
        spec,
        {"operations": [{"op": "update_edge", "id": "edge-condition-no", "branch_role": "no", "label": "YES"}]},
    )
    report = validate_diagram.validate_spec(patched)
    assert_true(report["final_decision"] == "fail", "invalid branch label must fail validation")


def main() -> int:
    test_patch_only_target_edge()
    with tempfile.TemporaryDirectory() as tmp_dir:
        test_cli_patch_and_validation(Path(tmp_dir))
    test_patch_rejects_invalid_result()
    print("PASS test_diagram_patcher")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
