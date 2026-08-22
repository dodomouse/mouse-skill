#!/usr/bin/env python3
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
SKILL = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("architecture_map", SKILL / "scripts" / "architecture_map.py")
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

SCHEMA_PATH = SKILL / "schemas" / "architecture-map.schema.json"
schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
Draft202012Validator.check_schema(schema)
schema_validator = Draft202012Validator(schema)

expected_prefixes = {
    "sources": "SRC",
    "domains": "DOM",
    "bounded_contexts": "CTX",
    "modules": "MOD",
    "contracts": "CON",
    "dependencies": "DEP",
    "quality_scenarios": "QAS",
    "decisions": "ADR",
    "review_findings": "FND",
    "refactoring": "REF",
    "gaps": "GAP",
}
expected_schema_defs = {
    "sources": "sourceEntity",
    "domains": "domainEntity",
    "bounded_contexts": "contextEntity",
    "modules": "moduleEntity",
    "contracts": "contractEntity",
    "dependencies": "dependencyEntity",
    "quality_scenarios": "qualityScenarioEntity",
    "decisions": "decisionEntity",
    "review_findings": "findingEntity",
    "refactoring": "refactoringEntity",
    "gaps": "gapEntity",
}

# Bind the independently maintained schema and validator constants so a core
# contract change cannot silently land in only one implementation.
assert tuple(expected_prefixes) == module.COLLECTIONS
assert module.COLLECTION_ID_PREFIXES == expected_prefixes
assert schema["properties"]["schema_version"]["const"] == module.SCHEMA_VERSION
assert set(schema["$defs"]["entity"]["properties"]["lifecycle_state"]["enum"]) == module.LIFECYCLES
assert set(schema["$defs"]["entity"]["properties"]["evidence_status"]["enum"]) == module.EVIDENCE
for collection, definition in expected_schema_defs.items():
    assert schema["properties"][collection]["items"]["$ref"] == f"#/$defs/{definition}"
    pattern = schema["$defs"][definition]["allOf"][1]["properties"]["id"]["pattern"]
    assert pattern == f"^{expected_prefixes[collection]}-"
assert schema["$defs"]["entity"]["patternProperties"]["_ref$"] == {"type": "string"}
assert schema["$defs"]["entity"]["patternProperties"]["_refs$"] == {
    "type": "array",
    "items": {"type": "string"},
}

expected = {"domain-analysis", "bounded-context-design", "module-design", "dependency-analysis", "architecture-review", "architecture-document", "adr-management", "refactoring-planning"}
actual = {p.stem for p in (SKILL / "references").glob("*.md")}
assert actual == expected, (actual, expected)
assert not (SKILL / "skills").exists(), "architecture operations must remain references, not nested Skills"
paths = [SKILL / "templates/architecture-map.md", SKILL / "examples/mouse-finance/architecture-map.md", SKILL / "examples/mouse-terminal/architecture-map.md"]
repo_template = ROOT / "codex_context/templates/architecture-map.md"
if repo_template.exists():
    paths.append(repo_template)
for path in paths:
    value = module.load_map(path)
    assert not module.validate(value), path
    assert not list(schema_validator.iter_errors(value)), path
invalid = module.load_map(SKILL / "templates/architecture-map.md")
invalid["unexpected"] = True
invalid["project"]["working_tree"] = "invalid"
invalid["snapshot"]["evidence_scope"] = "invalid"
assert module.validate(invalid), "schema-invalid map must fail"
assert list(schema_validator.iter_errors(invalid)), "JSON schema must reject schema-invalid map"
valid = module.load_map(SKILL / "templates/architecture-map.md")
for mutate in (
    lambda value: value["project"].update(name=3),
    lambda value: value["project"].update(repository=["x"]),
    lambda value: value["domains"].append({"id": "DOM-invalid-lifecycle", "lifecycle_state": ["current"]}),
    lambda value: value["domains"].append({"id": "DOM-invalid-evidence", "evidence_status": {"x": 1}}),
):
    candidate = copy.deepcopy(valid)
    mutate(candidate)
    assert module.validate(candidate), candidate
    assert list(schema_validator.iter_errors(candidate)), candidate

# Every collection is bound to its own stable ID namespace in both validators.
prefixes = list(expected_prefixes.values())
for index, (collection, prefix) in enumerate(expected_prefixes.items()):
    wrong_prefix = prefixes[(index + 1) % len(prefixes)]
    candidate = copy.deepcopy(valid)
    candidate[collection].append({"id": f"{wrong_prefix}-WRONG-COLLECTION"})
    assert module.validate(candidate), collection
    assert list(schema_validator.iter_errors(candidate)), collection

# Reference fields are typed fail-closed. This includes extension fields and
# nested metadata, not just the reference names present in today's examples.
for field, bad_value in (
    ("owner_ref", 7),
    ("owner_ref", None),
    ("owner_ref", []),
    ("owner_refs", "SRC-ONE"),
    ("owner_refs", ["SRC-ONE", 7]),
    ("owner_refs", None),
):
    candidate = copy.deepcopy(valid)
    candidate["sources"].append({"id": "SRC-ONE", "metadata": {field: bad_value}})
    assert module.validate(candidate), (field, bad_value)
    assert list(schema_validator.iter_errors(candidate)), (field, bad_value)

# Every well-typed reference must close over the complete map ID set, including
# nested extension fields and every element of a *_refs array.
candidate = copy.deepcopy(valid)
candidate["sources"].append({"id": "SRC-ONE"})
candidate["domains"].append(
    {
        "id": "DOM-ONE",
        "source_ref": "SRC-MISSING",
        "metadata": {"related_refs": ["SRC-ONE", "MOD-MISSING"]},
    }
)
errors = module.validate(candidate)
assert any("SRC-MISSING" in error for error in errors), errors
assert any("MOD-MISSING" in error for error in errors), errors

closed = copy.deepcopy(valid)
closed["sources"].append({"id": "SRC-ONE"})
closed["modules"].append({"id": "MOD-ONE"})
closed["domains"].append(
    {
        "id": "DOM-ONE",
        "source_ref": "SRC-ONE",
        "metadata": {"related_refs": ["SRC-ONE", "MOD-ONE"]},
    }
)
assert not module.validate(closed), module.validate(closed)
assert not list(schema_validator.iter_errors(closed))
assert module.load_map(repo_template) == module.load_map(SKILL / "templates/architecture-map.md") if repo_template.exists() else True
print("PASS: Architecture cluster and Architecture Map examples are valid")
