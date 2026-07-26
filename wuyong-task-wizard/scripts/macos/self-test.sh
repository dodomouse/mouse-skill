#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"

required_files=(
  "SKILL.md"
  "VERSION"
  "references/routing-matrix.md"
  "references/internal-skill-coverage.md"
  "references/legacy-input-normalization.md"
  "templates/task-wizard-output-template.md"
  "scripts/parse_task_wizard_activation.py"
)
for relative in "${required_files[@]}"; do
  test -f "$skill_dir/$relative"
done

line_count="$(wc -l < "$skill_dir/SKILL.md")"
if (( line_count > 300 )); then
  echo "SKILL.md exceeds 300 lines: $line_count" >&2
  exit 1
fi

combined="$skill_dir/SKILL.md $skill_dir/references/routing-matrix.md $skill_dir/references/internal-skill-coverage.md"
for marker in \
  "minimum_model_class: strong-agentic-coding-model" \
  "gpt-5.6-sol" \
  "weak_model_compatibility: best-effort" \
  "Direct Execution" \
  "Managed Workflow" \
  "Verification Gate" \
  "startup_references_loaded: 0" \
  "default_runtime_artifacts: none" \
  "default_user_confirmations: 0"; do
  if ! grep -Fq "$marker" $combined; then
    echo "missing strong-model marker: $marker" >&2
    exit 1
  fi
done

for marker in \
  "wuyong-bugfix-discipline" \
  "wuyong-diagnose-loop" \
  "wuyong-tdd-slice" \
  "wuyong-change-impact-reviewer" \
  "wuyong-verification-orchestrator" \
  "wuyong-external-capability-adapter" \
  "wuyong-optimize-test" \
  "Full Load Gate"; do
  if grep -Fq "$marker" $combined; then
    echo "removed marker remains: $marker" >&2
    exit 1
  fi
done

python3 - "$skill_dir/scripts/parse_task_wizard_activation.py" <<'PY'
import importlib.util
import sys

path = sys.argv[1]
spec = importlib.util.spec_from_file_location("installed_wizard_activation", path)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
result = module.parse_activation_text("使用 Superpowers 完成任务")
assert result["legacy_request"] == "superpowers"
assert result["normalized_to"] == "wizard-strict-execution"
assert result["external_provider_called"] is False
assert "支持已移除" in result["legacy_notice"]

supervisor = module.parse_activation_text("$wuyong-task-wizard -s 修复问题")
assert supervisor["supervisor_requested"] is True
assert supervisor["activation_flag"] == "-s"
assert supervisor["external_provider_called"] is False
PY

for marker in \
  "supervisor_compatibility_status: blocked-control-plane-removed" \
  "worker_mode_required: false" \
  "worker_cohort_required: false" \
  "solo_execution_allowed: true" \
  "普通任务继续使用 Direct Execution"; do
  grep -Fq "$marker" "$skill_dir/references/legacy-input-normalization.md"
done

for marker in \
  "无真实 Subagent 能力时默认降级为单 Agent 连续执行" \
  "只有用户明确把真实并行设为硬前提时才阻断"; do
  grep -Fq "$marker" "$skill_dir/SKILL.md"
done

for marker in "结果" "主要修改" "验证结果" "剩余风险"; do
  grep -Fq "$marker" "$skill_dir/templates/task-wizard-output-template.md"
done

echo "wuyong-task-wizard self-test passed."
