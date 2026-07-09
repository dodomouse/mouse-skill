#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"
skill_name="$(basename "$skill_dir")"

required_files=(
  "SKILL.md"
  "VERSION"
  "README.md"
  "skill.capability.json"
  "agents/openai.yaml"
  "references/README.md"
  "references/senior-global-code-review.md"
  "scripts/install.sh"
  "scripts/install.ps1"
  "scripts/code_map_review_context.py"
  "scripts/codex_review.py"
  "scripts/self-test.sh"
  "scripts/self-test.ps1"
  "scripts/macos/install.sh"
  "scripts/macos/self-test.sh"
  "scripts/linux/install.sh"
  "scripts/linux/self-test.sh"
  "scripts/windows/install.ps1"
  "scripts/windows/self-test.ps1"
)

for relative in "${required_files[@]}"; do
  test -f "$skill_dir/$relative"
done

test -s "$skill_dir/VERSION"
grep -Eq "^name:[[:space:]]+$skill_name[[:space:]]*$" "$skill_dir/SKILL.md"
grep -Eq "^description:[[:space:]]+.+$" "$skill_dir/SKILL.md"

patterns=(
  "Knowledge Preflight"
  "knowledgeUsageLedger"
  "knowledgeContributionProposals"
  "proposal-only"
  "CONFIRMED"
  "LIKELY_RISK"
  "INCONCLUSIVE"
  "NOT_APPLICABLE"
  "impactSurface"
  "evidenceChain"
  "stateWrites"
  "downstreamConsumers"
  "AISKILL_CODEX_REVIEW_YOLO"
  "accepted/actionable"
  "select_target"
  "Code Map Review Context"
  "code_map_status"
)

for pattern in "${patterns[@]}"; do
  if ! grep -R -Fq "$pattern" "$skill_dir/SKILL.md" "$skill_dir/README.md" "$skill_dir/references" "$skill_dir/scripts/codex_review.py"; then
    echo "Missing required pattern for $skill_name: $pattern" >&2
    exit 1
  fi
done

repo_root="$(cd "$skill_dir/.." && pwd)"
python3 "$repo_root/scripts/run_codereview_selftest.py"
python3 "$repo_root/scripts/run_codereview_code_map_integration_selftest.py"

echo "$skill_name self-test passed."
