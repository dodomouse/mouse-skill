#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"

for relative in \
  SKILL.md \
  VERSION \
  references/natural-prose.md \
  internal-runtime/natural-prose/natural_prose.py \
  internal-runtime/natural-prose/naturalness_rules.py \
  internal-runtime/natural-prose/selftest.py \
  internal-runtime/agent-context/agent_context.py \
  internal-runtime/agent-context/agent-context-pack-v1.schema.json \
  internal-runtime/agent-context/selftest.py \
  internal-runtime/session-store/wizard_session_store.py \
  internal-runtime/session-store/selftest.py.source \
  internal-modules/legacy-invocation-map.json \
  scripts/wuyong_route_engine.py \
  scripts/parse_task_wizard_activation.py; do
  test -f "$skill_dir/$relative"
done

python3 "$skill_dir/internal-runtime/agent-context/selftest.py" >/dev/null
python3 "$skill_dir/internal-runtime/natural-prose/selftest.py" >/dev/null
python3 "$skill_dir/internal-runtime/session-store/selftest.py.source" >/dev/null

python3 - "$skill_dir" <<'PY'
import importlib.util
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
wizard = (root / "SKILL.md").read_text(encoding="utf-8")
for marker in (
    "Instruction Analysis", "Risk Classification", "Authorization Boundary",
    "Optional Runtime Admission", "Verification Gate", "Final Reporting",
    "default_execution: direct", "managed_runtime_only_when_needed: true",
    "runtime_modules_loaded: 0", "runtime_artifacts_created: wizard-session-pair",
    "wizard_session_retention: 3",
    "task_context_loaded: false", "workflow_loaded: false",
    "startup_references_loaded: 0",
):
    assert marker in wizard, marker

aliases = json.loads(
    (root / "internal-modules" / "legacy-invocation-map.json").read_text(encoding="utf-8")
)["legacy_aliases"]
expected = ("wuyong-habit-ultra", "wuyong-habit-full", "wuyong-habit-lite", "wuyong-loop-task")
for name in expected:
    assert aliases[name]["load_components"] == []
    assert aliases[name]["create_runtime_artifact"] is False
    assert aliases[name]["user_confirmation"] is False

path = root / "scripts" / "parse_task_wizard_activation.py"
spec = importlib.util.spec_from_file_location("installed_wizard_activation", path)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
direct = module.parse_activation_text("$wuyong-task-wizard 修复单文件")
assert direct["requested_modifiers"] == []
assert direct["runtime_artifact_created"] is False
for name in expected:
    result = module.parse_activation_text(f"${name} 修复问题")
    assert name in result["legacy_aliases"]
    assert result["runtime_artifact_created"] is False
    assert not any(item.get("loaded_components") for item in result["normalization_records"])
loop = module.parse_activation_text("$wuyong-loop-task 修复问题")
assert "bounded-recovery" in loop["requested_modifiers"]
assert loop["runtime"] == "wuyong-workflow-runtime"
PY

echo "wuyong-task-wizard self-test passed."
