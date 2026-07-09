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

test -f "$skill_dir/MODULE.md"
test -f "$skill_dir/VERSION"
test -f "$skill_dir/README.md"
test -f "$skill_dir/config.yaml"
test -f "$skill_dir/references/mode-contract.md"
test -f "$skill_dir/references/profile-selection.md"
test -f "$skill_dir/references/concurrency-contract.md"
test -f "$skill_dir/references/playdown-integration.md"
test -f "$skill_dir/references/publish-boundary.md"

grep -q "name: wuyong-habit" "$skill_dir/MODULE.md"
grep -q "canonical_habit_skill: wuyong-habit" "$skill_dir/MODULE.md"
grep -q "baseline_is_preference_not_hard_floor: true" "$skill_dir/config.yaml"
grep -q "legal_downshift_below_baseline: true" "$skill_dir/config.yaml"

PYTHONPATH="$repo_dir/scripts" python3 "$repo_dir/scripts/run_habit_profile_resolution_selftest.py" >/dev/null
PYTHONPATH="$repo_dir/scripts" python3 "$repo_dir/scripts/run_habit_adaptive_concurrency_selftest.py" >/dev/null
PYTHONPATH="$repo_dir/scripts" python3 "$repo_dir/scripts/run_habit_agent_pool_continuity_selftest.py" >/dev/null

echo "wuyong-habit self-test passed."
