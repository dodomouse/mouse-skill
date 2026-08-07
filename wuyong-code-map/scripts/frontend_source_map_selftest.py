#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import json
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    script = Path(__file__).with_name("frontend_source_map_validate.py")
    spec = importlib.util.spec_from_file_location("frontend_source_map_validate", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fixtures = root / "selftests" / "frontend-source-map"
    schema = json.loads((root / "templates" / "frontend-source-map.schema.json").read_text(encoding="utf-8"))
    page_schema = schema["properties"]["pages"]["items"]
    assert "evidence_refs" in page_schema["required"]
    assert page_schema["properties"]["evidence_refs"]["minItems"] == 1
    assert module.validate([]) == ["payload must be an object"]
    good = json.loads((fixtures / "pass.json").read_text(encoding="utf-8"))
    bad = json.loads((fixtures / "fail-path-and-evidence.json").read_text(encoding="utf-8"))
    bad_types = json.loads((fixtures / "fail-types.json").read_text(encoding="utf-8"))
    assert module.validate(good) == []
    problems = module.validate(bad)
    assert any("repository-relative" in item for item in problems)
    assert any("page page-orders has dangling evidence_ref missing-page" in item for item in problems)
    assert any("dangling evidence_ref" in item for item in problems)
    type_problems = module.validate(bad_types)
    assert any("page_id is missing" in item for item in type_problems)
    assert any("source_path must be" in item for item in type_problems)
    assert any("evidence_refs must be" in item for item in type_problems)
    assert any("line must be a positive integer" in item for item in type_problems)
    assert any("confidence is invalid" in item for item in type_problems)
    print(json.dumps({"status": "PASS", "checks": 12}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
