#!/usr/bin/env bash
set -euo pipefail

skill_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
repo_dir="$skill_dir"
while [[ "$repo_dir" != "/" && ! -f "$repo_dir/wuyong-skill-versions.md" ]]; do
  repo_dir="$(dirname "$repo_dir")"
done
[[ -f "$repo_dir/wuyong-skill-versions.md" ]] || {
  echo "repository root not found" >&2
  exit 1
}

grep -q "name: wuyong-habit-lite" "$skill_dir/MODULE.md"
grep -q "canonical_skill: wuyong-habit" "$skill_dir/MODULE.md"
grep -q "normalized_profile_hint: lite" "$skill_dir/MODULE.md"
grep -q "compatibility_entry: true" "$skill_dir/config.yaml"
grep -q "single_agent_fallback" "$skill_dir/MODULE.md"

PYTHONPATH="$repo_dir/scripts" python3 "$repo_dir/scripts/run_habit_profile_resolution_selftest.py" >/dev/null
PYTHONPATH="$repo_dir/scripts" python3 "$repo_dir/scripts/run_habit_agent_pool_continuity_selftest.py" >/dev/null

echo "wuyong-habit-lite compatibility self-test passed."
