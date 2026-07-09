#!/usr/bin/env python3
"""Selftests for deterministic DiagramSpec rendering."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path


MODULE_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = MODULE_ROOT / "scripts"
FIXTURE_DIR = MODULE_ROOT / "selftests" / "fixtures"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import render_diagram  # noqa: E402


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def load(name: str) -> dict:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def test_minimal_flow_render(tmp: Path) -> None:
    spec = json.loads((MODULE_ROOT / "templates" / "diagram-spec.example.json").read_text(encoding="utf-8"))
    spec_path = tmp / "minimal.diagram.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    manifest = render_diagram.render_outputs(spec_path, tmp / "out", {"svg", "html"}, validate=True)
    svg_path = tmp / "out" / manifest["outputs"]["svg"]
    html_path = tmp / "out" / manifest["outputs"]["html"]
    ET.parse(svg_path)
    assert_true(html_path.exists(), "HTML artifact missing")
    assert_true('id="node-start"' in svg_path.read_text(encoding="utf-8"), "node DOM id missing")


def test_chinese_and_english_escape() -> None:
    spec = load("branch-routing-regression.diagram.json")
    svg = render_diagram.render_svg(spec)
    assert_true("条件是否满足？" in svg, "Chinese text missing")
    spec["nodes"][0]["text"] = 'Check <value> & "quote"'
    escaped = render_diagram.render_svg(spec)
    assert_true("Check &lt;value&gt; &amp;" in escaped, "XML escaping failed")


def test_all_fixtures_render_and_validate(tmp: Path) -> None:
    for fixture in sorted(FIXTURE_DIR.glob("*.diagram.json")):
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT_DIR / "render_diagram.py"),
                "--spec",
                str(fixture),
                "--output-dir",
                str(tmp / fixture.stem),
                "--formats",
                "svg,html,mmd,dot",
                "--validate",
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        assert_true(result.returncode == 0, f"{fixture.name} render failed: {result.stderr}")
        manifest = json.loads(result.stdout)
        assert_true(manifest["validation_status"] == "pass", f"{fixture.name} validation not pass")


def test_deterministic_render() -> None:
    spec = load("approval-flow.diagram.json")
    assert_true(render_diagram.render_svg(spec) == render_diagram.render_svg(spec), "render output changed between runs")


def test_png_adapter_blocked(tmp: Path) -> None:
    fixture = FIXTURE_DIR / "approval-flow.diagram.json"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_DIR / "render_diagram.py"),
            "--spec",
            str(fixture),
            "--output-dir",
            str(tmp / "png"),
            "--formats",
            "svg,png",
            "--validate",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert_true(result.returncode == 0, result.stderr)
    manifest = json.loads(result.stdout)
    assert_true(manifest["png_status"] == "blocked", "PNG must be blocked when adapter is unavailable")
    assert_true("png" not in manifest["outputs"], "PNG artifact must not be forged")


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)
        test_minimal_flow_render(tmp)
        test_chinese_and_english_escape()
        test_all_fixtures_render_and_validate(tmp)
        test_deterministic_render()
        test_png_adapter_blocked(tmp)
    print("PASS test_diagram_renderer")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
