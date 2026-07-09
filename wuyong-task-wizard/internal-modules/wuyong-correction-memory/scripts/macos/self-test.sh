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
  "references/benchmark-absorption.md"
  "references/correction-capture-policy.md"
  "references/recall-policy.md"
  "references/promotion-policy.md"
  "references/self-improving-memory.md"
  "references/correction-taxonomy.md"
  "templates/correction-entry-template.md"
  "templates/error-entry-template.md"
  "templates/feature-request-entry-template.md"
  "templates/reflection-entry-template.md"
  "templates/self-improving-index-template.md"
  "templates/avoidance-checklist-template.md"
  "templates/correction-promotion-proposal-template.md"
  "selftests/correction-memory-cases.md"
  "scripts/tool.py"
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

for pattern in "定位" "外部 benchmark 吸收原则" "优先入口" "核心约束" "标准流程" "按需读取" "交付与验证" "Capture" "Recall" "Avoid" "Promote" "Discard" "capture" "recall" "avoid" "promote" "discard"; do
  grep -Fq "$pattern" "$skill_dir/SKILL.md"
done

for pattern in "self-improving" "HOT" "WARM" "COLD" "errors.md" "feature-requests.md" "reflections.md" "脱敏" "Postflight Learning Summary"; do
  grep -Fq "$pattern" "$skill_dir/SKILL.md" "$skill_dir/references/self-improving-memory.md" "$skill_dir/README.md"
done

for pattern in "log-correction" "log-error" "log-feature" "log-reflection" "preflight" "postflight" "sanitize_text"; do
  grep -Fq "$pattern" "$skill_dir/scripts/tool.py"
done

for pattern in "self-improvement" "extract-learnings" "no-vendor" "Wuyong adaptation" "Wuyong adaptations"; do
  grep -Fq "$pattern" "$skill_dir/references/benchmark-absorption.md"
done

python3 "$skill_dir/../scripts/run_self_improving_selftest.py" >/dev/null

echo "$skill_name self-test passed."
