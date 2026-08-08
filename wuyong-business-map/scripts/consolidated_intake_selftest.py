#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import json
from pathlib import Path


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    semantics = load("frontend_semantics", Path(__file__).with_name("frontend_business_semantics_validate.py"))
    external = load("external_reference", Path(__file__).with_name("external_reference_validate.py"))
    source_lint = load("canonical_source_lint", Path(__file__).with_name("business_source_lint.py"))
    external_schema = json.loads((root / "templates" / "external-reference-intake.schema.json").read_text(encoding="utf-8"))
    frontend_schema = json.loads((root / "templates" / "frontend-business-semantics.schema.json").read_text(encoding="utf-8"))
    assert set(source_lint.REQUIRED) <= set(external_schema["$defs"]["source"]["required"])
    assert {"claim_id", "claim_text", "source_ids", "review_status"} <= set(external_schema["$defs"]["claim"]["required"])
    assert "manual_testcase_mappings" in frontend_schema["required"]
    assert "navigation_path" in frontend_schema["properties"]["click_paths"]["items"]["required"]
    assert semantics.validate([]) == ["payload must be an object"]
    assert external.validate([]) == ["payload must be an object"]
    frontend = root / "selftests" / "fixtures" / "frontend-business-semantics"
    good = json.loads((frontend / "pass.json").read_text(encoding="utf-8"))
    ordinary_input = json.loads((frontend / "pass-ordinary-input.json").read_text(encoding="utf-8"))
    incomplete = json.loads((frontend / "fail-mapping-and-navigation.json").read_text(encoding="utf-8"))
    invalid_types = json.loads((frontend / "fail-types.json").read_text(encoding="utf-8"))
    deprecated_policy = json.loads((frontend / "fail-deprecated-policy.json").read_text(encoding="utf-8"))
    assert semantics.validate(good) == []
    assert semantics.validate(ordinary_input) == []
    invalid_input = json.loads(json.dumps(ordinary_input))
    invalid_input["click_paths"][0]["steps"][0]["input_mode"] = "shell"
    assert any("input_mode is invalid" in item for item in semantics.validate(invalid_input))
    incomplete_problems = semantics.validate(incomplete)
    assert any(".input must be a string" in item for item in incomplete_problems)
    assert any(".gap must be a string" in item for item in incomplete_problems)
    assert any("navigation_path" in item for item in incomplete_problems)
    type_problems = semantics.validate(invalid_types)
    assert any("control_id is required" in item for item in type_problems)
    assert any("target_control is required" in item for item in type_problems)
    assert any("status is invalid" in item for item in type_problems)
    assert any("input_mode is invalid" in item for item in type_problems)
    deprecated_policy_problems = semantics.validate(deprecated_policy)
    assert any("manual_only is execution policy" in item for item in deprecated_policy_problems)
    assert any("blocked_until_explicit_desktop_input_authorization is execution policy" in item for item in deprecated_policy_problems)
    fixtures = root / "selftests" / "fixtures" / "external-reference-intake"
    expected = {
        "adopt-empty-claims.json": False,
        "adopt-review-required.json": False,
        "article-workflow-assets.json": True,
        "canonical-claim-type-bypass.json": False,
        "canonical-lint-violation.json": False,
        "inaccessible-webpage.json": False,
        "vendor-violation.json": False,
        "vendor-token-variants.json": False,
        "verification-skills.json": True,
    }
    for filename, should_pass in expected.items():
        payload = json.loads((fixtures / filename).read_text(encoding="utf-8"))
        problems = external.validate(payload)
        assert (not problems) is should_pass, (filename, problems)
    empty_problems = external.validate(json.loads((fixtures / "adopt-empty-claims.json").read_text(encoding="utf-8")))
    review_problems = external.validate(json.loads((fixtures / "adopt-review-required.json").read_text(encoding="utf-8")))
    type_bypass_problems = external.validate(json.loads((fixtures / "canonical-claim-type-bypass.json").read_text(encoding="utf-8")))
    vendor_problems = external.validate(json.loads((fixtures / "vendor-token-variants.json").read_text(encoding="utf-8")))
    assert any("requires at least one" in item for item in empty_problems)
    assert any("review_required claim" in item for item in review_problems)
    assert any("claim_id must be a string" in item for item in type_bypass_problems)
    assert any("non-empty strings" in item for item in vendor_problems)
    assert any("no-vendor policy" in item for item in vendor_problems)
    print(json.dumps({"status": "PASS", "checks": 30}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
