#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import json
from pathlib import Path


def main() -> int:
    path = Path(__file__).with_name("resume_load_plan.py")
    spec = importlib.util.spec_from_file_location("resume_load_plan", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    plan = module.build_plan(
        {"task_id": "task-1", "workflow_id": "workflow-1"},
        {"artifact_links": ["artifact://manifest-1"]},
    )
    assert module.validate_plan(plan) == []
    assert plan["bootstrap_evidence"] == module.BOOTSTRAP_EVIDENCE
    assert plan["artifact_links"] == ["artifact://manifest-1"]
    assert plan["raw_evidence_loaded_by_link_only"] is True
    assert plan["load_additional_context_on_demand"] is True
    assert plan["full_history_default"] is False
    assert plan["all_skill_documents_default"] is False
    invalid = dict(plan, bootstrap_evidence=["full_history"])
    assert module.validate_plan(invalid)
    print(json.dumps({"status": "PASS", "checks": 8}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
