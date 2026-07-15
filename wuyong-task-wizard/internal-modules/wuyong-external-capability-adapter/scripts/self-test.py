#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[3]
ADAPTER = Path(__file__).resolve().with_name("adapter.py")
spec = importlib.util.spec_from_file_location("adapter_under_test", ADAPTER)
if spec is None or spec.loader is None:
    raise SystemExit("cannot load adapter")
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

payload = module.build_method_invocation(
    phase="debugging",
    provider_observation={
        "provider_id": "superpowers",
        "provider_status": "present",
        "identity_status": "verified",
        "host_skill_catalog": ["superpowers:systematic-debugging"],
        "installed_version": "5.1.3",
        "version_status": "audited-equal",
        "evidence": ["selftest-fixture"],
    },
    policy_decision={
        "decision_id": "policy-selftest",
        "decision": "allow",
        "allowed_actions": ["read"],
        "forbidden_actions": ["commit", "push"],
    },
    manifest=None,
    input_ref="selftest",
)
schema = SKILL_ROOT / "schemas" / "wuyong-method-invocation.schema.json"
problems = module.validate_method_invocation(payload, schema)
if problems:
    print(json.dumps({"status": "FAIL", "problems": problems}, ensure_ascii=False, indent=2))
    raise SystemExit(1)
print("PASS external capability adapter selftest")
