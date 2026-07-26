#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"
skill_name="$(basename "$skill_dir")"

required_files=(
  "MODULE.md"
  "VERSION"
  "README.md"
  "references/README.md"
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
grep -Eq "^name:[[:space:]]+$skill_name[[:space:]]*$" "$skill_dir/MODULE.md"
grep -Eq "^description:[[:space:]]+.+$" "$skill_dir/MODULE.md"
grep -Fq "核心约束" "$skill_dir/MODULE.md"
grep -Fq "标准流程" "$skill_dir/MODULE.md"
grep -Fq "## 适用场景" "$skill_dir/README.md"
grep -Fq "## 自检" "$skill_dir/README.md"

case "$skill_name" in
  wuyong-skill-auditor)
    patterns=("CUSTOM_SKILL_SPEC.md" "wuyong-skill-versions.md" "no-vendor" "pass" "partial" "blocked" "unverified" "no-menu" "Direct Execution" "Managed Workflow" "Verification Gate" "按风险" "prompt pack" "selftest" "唯一公开入口" "healthcheck" "不要求用户选择内部 skill 名称" "root storage layout" "existing governance" "migration proposal" "initialization" "path contract" "canonical internal skill coverage" "legacy normalization" "trigger-eval" "non-trigger" "vendored source")
    ;;
  wuyong-hmex-intake)
    patterns=("Human" "Machine" "Evidence" "eXception" "work order" "exit contract")
    ;;
  wuyong-knowledge-router)
    patterns=("CONTEXT_ROOT" "ARTIFACT_ROOT" "KNOWLEDGE_ROOT" "sensitive material" "knowledge-update-proposal")
    ;;
  wuyong-code-map)
    patterns=("只读" "code map" "entrypoints" "boundaries" "no-touch")
    ;;
  wuyong-testcase-normalizer)
    patterns=("normalized testcase" "traceability" "gap report" "executable" "needs_clarification")
    ;;
  wuyong-interface-designer)
    patterns=("contract" "interface" "options" "selected design" "ADR")
    ;;
  wuyong-vertical-slice-planner)
    patterns=("vertical slice" "task graph" "acceptance" "evidence" "rollback")
    ;;
  wuyong-evidence-guardian)
    patterns=("ARTIFACT_ROOT" "CONTEXT_ROOT" "evidence manifest" "raw evidence" "pass" "partial" "blocked" "unverified")
    ;;
  *)
    echo "Unsupported support skill: $skill_name" >&2
    exit 1
    ;;
esac

for pattern in "${patterns[@]}"; do
  if ! grep -R -Fq "$pattern" "$skill_dir/MODULE.md" "$skill_dir/README.md" "$skill_dir/references" "$skill_dir/templates"; then
    echo "Missing required pattern for $skill_name: $pattern" >&2
    exit 1
  fi
done

for retired in "空白激活" "首轮问题" "不直接执行" "5 项主菜单" "6 项主菜单" "第 5 菜单" "question bank" "bugfix discipline" "orphan takeover" "default closeout sync" "closeout hook" "task wizard 默认收尾"; do
  if grep -R -Fq "$retired" "$skill_dir/MODULE.md" "$skill_dir/README.md" "$skill_dir/references" "$skill_dir/templates"; then
    echo "Retired Wizard contract found for $skill_name: $retired" >&2
    exit 1
  fi
done

echo "$skill_name self-test passed."
