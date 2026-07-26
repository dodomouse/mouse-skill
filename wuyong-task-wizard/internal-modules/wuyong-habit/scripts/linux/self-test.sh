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
grep -q "single_agent_fallback" "$skill_dir/MODULE.md"
grep -q "assignment_id" "$skill_dir/MODULE.md"
grep -q "started_at" "$skill_dir/MODULE.md"
grep -q "single_agent_is_not_real_parallel" "$skill_dir/references/concurrency-contract.md"
grep -q "minimum_runtime_identity_count: 2" "$skill_dir/references/concurrency-contract.md"
grep -q "parallel_only_for_independent_work_units: true" "$skill_dir/config.yaml"
grep -q "block_when_host_unavailable_only_if_real_parallel_required: true" "$skill_dir/config.yaml"

PYTHONPATH="$repo_dir/scripts" python3 "$repo_dir/scripts/run_habit_profile_resolution_selftest.py" >/dev/null

echo "wuyong-habit self-test passed."
