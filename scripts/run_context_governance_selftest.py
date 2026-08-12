#!/usr/bin/env python3
"""Selftests for Context Cost, invocation, pointers, vocabulary and no-op governance."""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import context_governance as governance
from evaluate_capability_behavior_delta import evaluate as evaluate_delta


SOURCE_SCHEMA = Path(__file__).resolve().parent.parent / "schemas" / "wuyong-skill-capability.schema.json"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def dump(path: Path, data: object) -> None:
    write(path, governance.stable_json(data))


def fixture(root: Path) -> None:
    write(
        root / "wuyong-skill-versions.md",
        '# Registry\n\n```json\n{"skills":[{"name":"wuyong-task-wizard","path":"wuyong-task-wizard","version":"1"}]}\n```\n',
    )
    skill_text = "---\nname: wuyong-task-wizard\ndescription: Deterministic task entry.\n---\n\n# Task\n\nWhen state recovery is required, read `references/state.md`.\n"
    write(root / "wuyong-task-wizard/SKILL.md", skill_text)
    write(root / "wuyong-task-wizard/VERSION", "1\n")
    write(root / "wuyong-task-wizard/references/state.md", "# State\n\nCAS is append-only.\n")
    capability = {
        "schema_version": "1.2",
        "skill": {"name": "wuyong-task-wizard", "path": "wuyong-task-wizard", "version": "1"},
        "invocation": {"user_entry": True, "model_discoverable": True, "internal_only": False},
        "routing": {"direct_activation": {"allowed": True}},
        "governance": {"native_capability_overlap": "low", "deterministic_value": "high", "behavior_delta": {"measurement_status": "not_measured", "evidence": []}},
    }
    dump(root / "wuyong-task-wizard/skill.capability.json", capability)
    pointers = {"schema_version": "1.0", "skills": {"wuyong-task-wizard": [{"path": "wuyong-task-wizard/references/state.md", "load_when": "state recovery is required", "role": "state contract"}]}}
    dump(root / governance.POINTERS, pointers)
    always_bytes = len(skill_text.encode()) + len("Deterministic task entry.".encode())
    always_tokens = governance.tokens_estimate(skill_text) + governance.tokens_estimate("Deterministic task entry.")
    dump(root / governance.BASELINE, {"skills": {"wuyong-task-wizard": {"always_loaded_bytes": always_bytes, "always_loaded_tokens_estimate": always_tokens}}})
    dump(root / governance.VOCABULARY, {"schema_version": "1.0", "terms": [{"term": "State Contract", "canonical_definition": "Persistent invariant.", "owner": "wuyong-task-wizard/references/state.md", "aliases": ["ledger state"], "avoid": [], "status": "stable"}]})
    dump(root / governance.MODULE_REGISTRY, {"modules": []})
    (root / "schemas").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SOURCE_SCHEMA, root / "schemas/wuyong-skill-capability.schema.json")


def main() -> int:
    cases: list[str] = []
    with tempfile.TemporaryDirectory(prefix="context-governance-") as raw:
        root = Path(raw)
        fixture(root)
        first = governance.audit(root)
        second = governance.audit(root)
        assert first == second and first["status"] == "PASS", first
        cases.append("deterministic-baseline-and-invocation")

        skill_path = root / "wuyong-task-wizard/SKILL.md"
        original = skill_path.read_text(encoding="utf-8")
        skill_path.write_text(original + ("always loaded expansion " * 80), encoding="utf-8")
        increased = governance.audit(root)
        assert increased["skills"][0]["delta_from_baseline"]["regression"] is True
        skill_path.write_text(original, encoding="utf-8")
        cases.append("always-loaded-regression")

        ref_path = root / "wuyong-task-wizard/references/state.md"
        original_ref = ref_path.read_text(encoding="utf-8")
        ref_path.write_text(original_ref + "conditional expansion\n", encoding="utf-8")
        conditional = governance.audit(root)
        assert conditional["skills"][0]["delta_from_baseline"]["always_loaded_bytes"] == 0
        assert conditional["skills"][0]["context_cost"]["conditional_bytes"] > len(original_ref.encode())
        ref_path.write_text(original_ref, encoding="utf-8")
        cases.append("conditional-not-always-loaded")

        pointer_path = root / governance.POINTERS
        pointer_data = json.loads(pointer_path.read_text(encoding="utf-8"))
        pointer_data["skills"]["wuyong-task-wizard"][0]["path"] = "wuyong-task-wizard/references/missing.md"
        dump(pointer_path, pointer_data)
        assert any("missing reference" in item for item in governance.audit(root)["problems"])
        fixture(root)
        write(root / "wuyong-task-wizard/references/orphan.md", "orphan\n")
        assert any("orphan references" in item for item in governance.audit(root)["problems"])
        fixture(root)
        pointer_data = json.loads(pointer_path.read_text(encoding="utf-8"))
        pointer_data["skills"]["wuyong-task-wizard"][0]["load_when"] = ""
        dump(pointer_path, pointer_data)
        assert any("invalid context pointer" in item for item in governance.audit(root)["problems"])
        fixture(root)
        pointer_data = json.loads(pointer_path.read_text(encoding="utf-8"))
        pointer_data["skills"]["wuyong-task-wizard"][0]["depends_on"] = ["wuyong-task-wizard/references/state.md"]
        dump(pointer_path, pointer_data)
        assert any("circular reference" in item for item in governance.audit(root)["problems"])
        cases.append("pointer-missing-orphan-invalid-circular")

        assert governance.classify_instruction("Analyze first and use best practices") == "likely_noop"
        assert governance.classify_instruction("commit and push require explicit user authorization") == "authorization_boundary"
        assert governance.classify_instruction("actual exit code evidence is required for PASS") == "evidence_requirement"
        assert governance.classify_instruction("no_touch path boundary must block") == "deterministic_guardrail"
        assert governance.classify_instruction("CAS state is immutable and append-only") == "deterministic_guardrail"
        cases.append("noop-false-positive-protection")

        fixture(root)
        vocab_path = root / governance.VOCABULARY
        vocab = json.loads(vocab_path.read_text(encoding="utf-8"))
        vocab["terms"].append({"term": "Other", "canonical_definition": "Other.", "owner": "missing.md", "aliases": ["ledger state"], "avoid": [], "status": "stable"})
        dump(vocab_path, vocab)
        vocab_problems = governance.audit(root)["problems"]
        assert any("alias conflict" in item for item in vocab_problems)
        assert any("unknown owner" in item for item in vocab_problems)
        vocab["terms"][0]["aliases"] = ["State Contract"]
        dump(vocab_path, vocab)
        assert any("self alias" in item for item in governance.audit(root)["problems"])
        cases.append("vocabulary-owner-alias-conflict-cycle")

        candidate = governance.environment_cache_candidates("公开 Skill 共 6 个：由 registry 生成")
        assert candidate and candidate[0]["action"] == "manual_review_only"
        cases.append("environment-cache-candidate-is-advisory")

        not_measured = evaluate_delta({"capability": "fixture", "measurement_status": "not_measured"})
        assert not_measured["status"] == "not_measured" and not_measured["delta"] is None
        assert evaluate_delta({"measurement_status": "not_measured", "baseline": {}})["status"] == "failed"
        run = {"model": "gpt-5.6-sol", "success": True, "rework_count": 1, "verification_quality": "pass", "false_positive_trigger": False, "missed_trigger": False, "tool_calls": 4, "context_cost": 100, "deterministic_risk_interceptions": 1}
        measured = evaluate_delta({"capability": "fixture", "measurement_status": "measured", "baseline": run, "treatment": {**run, "rework_count": 0, "context_cost": 80}})
        assert measured["status"] == "measured" and measured["delta"]["context_cost"] == -20
        cases.append("behavior-delta-not-measured-and-comparison")

    print(json.dumps({"status": "PASS", "cases": cases}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
