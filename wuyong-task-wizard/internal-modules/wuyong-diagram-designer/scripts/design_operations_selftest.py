#!/usr/bin/env python3
"""Run the actual pinned extractors/exporters, never a simulated renderer."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
import design_operations as operations


HTML = '''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Count comparison</title>
<style>body{font-family:system-ui,sans-serif;color:#2d3142;background:#f5f5f5;margin:0}
h1{height:40px;line-height:40px;margin:0}
svg{min-width:320px;display:block}.diagram-container{overflow-x:auto}</style></head><body>
<h1>Count comparison</h1><div class="diagram-container">
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180" role="img" aria-labelledby="sample-title sample-desc">
<title id="sample-title">Count comparison</title><desc id="sample-desc">A has four items and B has seven items.</desc>
<rect x="24" y="40" width="120" height="32" fill="#bf4520"/><text x="30" y="61" fill="white">A: 4</text>
<rect x="24" y="92" width="210" height="32" fill="#4f5d75"/><text x="30" y="113" fill="white">B: 7</text>
</svg></div></body></html>'''


class DesignOperationsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skills = Path(os.environ.get("AISKILL_SKILLS_ROOT", str(Path.home() / ".agents/skills")))
        try:
            cls.lock, cls.receipt, _ = operations._resolve(cls.skills)
        except (OSError, ValueError, operations.resources.ResourceError) as exc:
            raise unittest.SkipTest(f"fixed Diagram Design resources unavailable: {exc}")

    def request(self, root, **values):
        return {"skills_root": str(self.skills), "workspace_root": str(root), **values}

    def test_complete_type_inventory_and_real_native_contracts_are_not_generation(self):
        value = operations.inventory(self.skills)
        self.assertEqual(len(value["visual_types"]), 45)
        self.assertEqual(len(value["script_operations"]), 7)
        self.assertFalse(value["execution_completed"])
        self.assertTrue(all(item["actual_generation_coverage"] == "unverified" for item in value["visual_types"]))
        for item in [value["visual_types"][0], next(item for item in value["visual_types"] if item["id"] == "bar")]:
            operation = operations.build_design_operation({"skills_root": str(self.skills), "type": item["id"]})
            self.assertFalse(operation["execution_completed"])
            self.assertIn("Fixed source resource: references/type-" + item["id"], operation["instructions"])
            self.assertIn("<svg", operation["template"])
        with self.assertRaises(ValueError):
            operations.build_design_operation({"skills_root": str(self.skills), "type": "bar", "backend": "archify"})

    def test_three_real_importers_extract_inert_source_data(self):
        with tempfile.TemporaryDirectory(prefix="diagram-imports-") as raw:
            root = Path(raw)
            (root / "sample.mmd").write_text("flowchart LR\nA[Input] --> B[Output]\n", encoding="utf-8")
            (root / "sample.drawio").write_text('''<mxfile><diagram name="Page-1"><mxGraphModel><root>
<mxCell id="0"/><mxCell id="1" parent="0"/>
<mxCell id="a" value="Input" vertex="1" parent="1"><mxGeometry x="0" y="0" width="80" height="40" as="geometry"/></mxCell>
<mxCell id="b" value="Output" vertex="1" parent="1"><mxGeometry x="160" y="0" width="80" height="40" as="geometry"/></mxCell>
<mxCell id="ab" edge="1" source="a" target="b" parent="1"><mxGeometry relative="1" as="geometry"/></mxCell>
</root></mxGraphModel></diagram></mxfile>''', encoding="utf-8")
            scene = {"type": "excalidraw", "version": 2, "elements": [
                {"id": "a", "type": "rectangle", "x": 0, "y": 0, "width": 80, "height": 40, "isDeleted": False},
                {"id": "b", "type": "rectangle", "x": 160, "y": 0, "width": 80, "height": 40, "isDeleted": False},
                {"id": "ab", "type": "arrow", "x": 80, "y": 20, "width": 80, "height": 0,
                 "points": [[0, 0], [80, 0]], "startBinding": {"elementId": "a"}, "endBinding": {"elementId": "b"}}]}
            (root / "sample.excalidraw").write_text(json.dumps(scene), encoding="utf-8")
            (root / "sample.puml").write_text("@startuml\nAlice -> Bob: Request\nBob --> Alice: Response\n@enduml\n", encoding="utf-8")
            for name, suffix in (("mermaid", "mmd"), ("drawio", "drawio"), ("excalidraw", "excalidraw"), ("plantuml", "puml")):
                with self.subTest(importer=name):
                    path = root / ("sample." + suffix)
                    original = path.read_bytes()
                    result = operations.execute_operation("import-" + name, self.request(root, input=str(path)))
                    self.assertEqual(result["status"], "pass", result["stderr"])
                    self.assertIsInstance(result["ir"], dict)
                    self.assertEqual(path.read_bytes(), original)
            self.assertEqual(len(list(root.iterdir())), 4)

    def test_real_self_check_svg_export_and_unsafe_html_refusal(self):
        with tempfile.TemporaryDirectory(prefix="diagram-exports-") as raw:
            root = Path(raw); source = root / "sample.html"
            source.write_text(HTML, encoding="utf-8")
            checked = operations.execute_operation("check", self.request(root, input=str(source)))
            self.assertEqual(checked["status"], "pass", checked["stdout"] + checked["stderr"])
            exported = operations.execute_operation("export-svg", self.request(root, input=str(source), output="sample.svg"))
            self.assertEqual(exported["status"], "pass", exported["stderr"])
            self.assertGreater(exported["artifact"]["bytes"], 100)
            self.assertNotIn("fonts.googleapis", (root / "sample.svg").read_text(encoding="utf-8"))
            source.write_text(HTML.replace("</body>", '<script>fetch("https://example.test/")</script></body>'), encoding="utf-8")
            checked = operations.execute_operation("check", self.request(root, input=str(source)))
            self.assertEqual(checked["status"], "failed")
            with self.assertRaises(ValueError):
                operations.execute_operation("export-svg", self.request(root, input=str(source), output="../escape.svg"))

    def test_actual_png_export_or_honest_optional_dependency_skip(self):
        if operations._png_availability()["status"] != "available":
            self.skipTest("Playwright Chromium is not installed; no installation attempted")
        with tempfile.TemporaryDirectory(prefix="diagram-png-") as raw:
            root = Path(raw); source = root / "sample.html"
            source.write_text(HTML, encoding="utf-8")
            result = operations.execute_operation("export-png", self.request(root, input=str(source), output="sample.png", scale=1))
            self.assertEqual(result["status"], "pass", result.get("stderr", result))
            self.assertEqual((result["artifact"]["width"], result["artifact"]["height"]), (320, 180))

    def test_actual_host_hook_creates_checked_native_html_and_no_archify_fallback(self):
        with tempfile.TemporaryDirectory(prefix="diagram-host-") as raw:
            root = Path(raw); calls = []
            request = self.request(root, type="bar", output="native.html", content="A=4, B=7")
            def host(contract):
                calls.append(contract)
                return {"html": HTML, "fidelity_ledger": {"kept": ["A=4", "B=7"], "merged": [], "dropped": []}}
            result = operations.execute_design(request, host)
            self.assertEqual(result["status"], "pass", result)
            self.assertEqual(len(calls), 1)
            self.assertEqual(result["semantic_preservation"], "unverified")
            request = self.request(root, type="architecture", output="archify.html")
            with mock.patch.object(operations, "_archify", return_value={"returncode": 2, "stdout": "", "stderr": "unavailable"}):
                failed = operations.execute_design(request, host)
            self.assertEqual(failed["status"], "unavailable")
            self.assertEqual(len(calls), 1, "Archify failure must not invoke the native HTML callback")

    def test_tampered_upstream_code_is_rejected_before_execution(self):
        with tempfile.TemporaryDirectory(prefix="diagram-fixed-source-") as raw:
            root = Path(raw)
            installed = root / "bundle"
            shutil.copytree(self.receipt["resource_root"], installed)
            target = installed / operations.PREFIX / "scripts/mermaid_extract.py"
            with target.open("ab") as stream:
                stream.write(b"\nraise RuntimeError('must not execute')\n")
            with mock.patch.object(operations, "BUNDLE_ROOT", installed), self.assertRaises(operations.DesignOperationError):
                operations.inventory(root)

    def test_bundled_operation_does_not_require_external_managed_resources(self):
        with mock.patch.object(operations.resources, "inspect_resources", side_effect=AssertionError("external source must not be required")):
            value = operations.inventory(self.skills)
        self.assertEqual(value["source_identity"]["source_kind"], "bundled")
        self.assertEqual(value["source_identity"]["file_count"], 298)


if __name__ == "__main__":
    unittest.main()
