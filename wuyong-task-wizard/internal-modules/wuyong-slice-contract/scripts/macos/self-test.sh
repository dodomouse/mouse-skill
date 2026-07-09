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
  "templates/slice-contract-template.md"
  "references/complexity-budget.md"
  "scripts/install.sh"
  "scripts/install.ps1"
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
  "primary_goal"
  "primary_output"
  "allowed_reads"
  "allowed_writes"
  "allowed_files"
  "no_touch"
  "max_change_budget"
  "verification_command"
  "done_when"
  "stop_when"
  "pending"
  "running"
  "done"
  "partial"
  "blocked"
  "unverified"
  "out_of_scope"
)

for pattern in "${patterns[@]}"; do
  if ! grep -R -Fq "$pattern" "$skill_dir/SKILL.md" "$skill_dir/README.md" "$skill_dir/references" "$skill_dir/templates"; then
    echo "Missing required pattern for $skill_name: $pattern" >&2
    exit 1
  fi
done

echo "$skill_name self-test passed."
