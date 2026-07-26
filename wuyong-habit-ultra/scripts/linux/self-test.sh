#!/usr/bin/env bash
set -euo pipefail

skill_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

grep -q "name: wuyong-habit-ultra" "$skill_dir/SKILL.md"
grep -q "canonical_skill: wuyong-habit" "$skill_dir/SKILL.md"
grep -q "forced_profile: ultra" "$skill_dir/config.yaml"
grep -q "compatibility_entry: true" "$skill_dir/config.yaml"
grep -q "parallel_only_for_independent_work_units: true" "$skill_dir/config.yaml"
grep -q "owned_path_conflicts_serialize: true" "$skill_dir/config.yaml"
grep -q "assignment_id" "$skill_dir/SKILL.md"
grep -q "runtime_agent_id_or_spawn_call_id" "$skill_dir/SKILL.md"
grep -q "single_agent_fallback" "$skill_dir/SKILL.md"
grep -q "real_parallel_required: true" "$skill_dir/SKILL.md"

contract="$(cat "$skill_dir/SKILL.md" "$skill_dir/config.yaml")"
if grep -Eqi '^[[:space:]]*agent_floor[[:space:]]*:|^[[:space:]]*(baseline|declared|desired|effective)_target_agent(_count|s)?[[:space:]]*:|full[ _-]?load|continuous[ _-]?refill|(^|[^0-9])8[[:space:]]*(agent|subagent|个)|强制补位|持续补位' <<<"$contract"; then
  echo "Legacy fixed-concurrency contract remains." >&2
  exit 1
fi

echo "wuyong-habit-ultra compatibility self-test passed."
