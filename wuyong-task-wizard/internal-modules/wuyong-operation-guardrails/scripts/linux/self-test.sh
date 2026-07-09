#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"
skill_name="$(basename "$skill_dir")"

required_files=(
  "SKILL.md"
  "VERSION"
  "README.md"
  "references/README.md"
  "templates/README.md"
  "templates/guardrail-decision-template.md"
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
grep -Fq "核心约束" "$skill_dir/SKILL.md"
grep -Fq "标准流程" "$skill_dir/SKILL.md"
grep -Fq "## 适用场景" "$skill_dir/README.md"
grep -Fq "## 自检" "$skill_dir/README.md"

guardrail_patterns=("force push" "reset --hard" "git clean" "rm -rf" "allowed_paths" "no_touch_paths" "needs_user_decision" "sensitive material" "Markdown-only" "tmux send-keys" "interactive-session-control" "capture-pane")
for pattern in "${guardrail_patterns[@]}"; do
  if ! grep -R -Fq "$pattern" "$skill_dir/SKILL.md" "$skill_dir/README.md" "$skill_dir/references" "$skill_dir/templates" "$skill_dir/scripts"; then
    echo "Missing required pattern for $skill_name: $pattern" >&2
    exit 1
  fi
done

echo "$skill_name self-test passed."
