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
grep -Fq "internal support skill" "$skill_dir/SKILL.md"
grep -Fq "Lazy Load" "$skill_dir/SKILL.md"
grep -Fq "核心约束" "$skill_dir/SKILL.md"
grep -Fq "标准流程" "$skill_dir/SKILL.md"
grep -Fq "## 适用场景" "$skill_dir/README.md"
grep -Fq "## 自检" "$skill_dir/README.md"

case "$skill_name" in
  wuyong-runtime-trace)
    patterns=("runtime trace" "claim_evidence_map" "tools_used" "route_skill_evidence")
    ;;
  wuyong-policy-enforcer)
    patterns=("Policy Decision" "allow / block / needs_user_decision" "allowed paths" "no-touch paths" "desktop-input-authorized" "perform_secondary_action")
    ;;
  wuyong-context-budgeter)
    patterns=("minimal bootstrap" "resume_load_plan" "raw_evidence_loaded" "task_kb_full_loaded")
    ;;
  wuyong-verification-orchestrator)
    patterns=("Verification Gate" "acceptance_matrix" "completion_decision" "unverified")
    ;;
  wuyong-change-impact-reviewer)
    patterns=("Change Impact Report" "Diff Purpose Map" "Rollback Plan" "Review Recommendation")
    ;;
  wuyong-ci-adapter)
    patterns=("detected_ci" "minimal_commands" "full_commands" "ci_failure_mapping")
    ;;
  wuyong-environment-doctor)
    patterns=("environment_status" "runtime_versions" "missing_dependencies" "recommended_fix")
    ;;
  *)
    echo "Unsupported control plane skill: $skill_name" >&2
    exit 1
    ;;
esac

for pattern in "${patterns[@]}"; do
  if ! grep -R -Fq "$pattern" "$skill_dir/SKILL.md" "$skill_dir/README.md" "$skill_dir/references" "$skill_dir/templates"; then
    echo "Missing required pattern for $skill_name: $pattern" >&2
    exit 1
  fi
done

echo "$skill_name self-test passed."
