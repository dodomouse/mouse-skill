#!/usr/bin/env bash
set -euo pipefail

skill_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
repo_dir="$(cd "$skill_dir/.." && pwd)"

grep -q "name: wuyong-habit-ultra" "$skill_dir/SKILL.md"
grep -q "canonical_skill: wuyong-habit" "$skill_dir/SKILL.md"
grep -q "forced_profile: ultra" "$skill_dir/SKILL.md"
grep -q "执行硬规则" "$skill_dir/SKILL.md"
grep -q "允许降级原因" "$skill_dir/SKILL.md"
grep -q "Downshift Record" "$skill_dir/README.md"
grep -q "compatibility_entry: true" "$skill_dir/config.yaml"

PYTHONPATH="$repo_dir/scripts" python3 "$repo_dir/scripts/run_habit_profile_resolution_selftest.py" >/dev/null
PYTHONPATH="$repo_dir/scripts" python3 "$repo_dir/scripts/run_habit_ultra_gate_selftest.py" >/dev/null
PYTHONPATH="$repo_dir/scripts" python3 "$repo_dir/scripts/run_habit_agent_pool_continuity_selftest.py" >/dev/null

echo "wuyong-habit-ultra compatibility self-test passed."
