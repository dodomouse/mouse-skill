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
  "references/sync-matrix.md"
  "references/agent-memory-policy.md"
  "references/closeout-routing.md"
  "templates/README.md"
  "templates/closeout-sync-report-template.md"
  "templates/docs-sync-proposal-template.md"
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

patterns=(
  "closeout"
  "README"
  "AGENTS.md"
  "docs"
  "CONTEXT_ROOT"
  "ARTIFACT_ROOT"
  "KNOWLEDGE_ROOT"
  "proposal"
  "raw evidence"
  "updated"
  "unchanged"
  "needs-review"
  "blocked"
  "普通 Direct Execution 不加载"
  "不是公开入口"
  "不新增主菜单项"
  "Closeout Sync Report"
  "Docs Sync Proposal"
)

for pattern in "${patterns[@]}"; do
  if ! grep -R -Fq "$pattern" "$skill_dir/MODULE.md" "$skill_dir/README.md" "$skill_dir/references" "$skill_dir/templates"; then
    echo "Missing required pattern for $skill_name: $pattern" >&2
    exit 1
  fi
done

test -x "$skill_dir/scripts/install.sh"
test -x "$skill_dir/scripts/self-test.sh"
grep -Fq "INTERNAL_MODULE_INSTALL_BLOCKED" "$skill_dir/scripts/linux/install.sh"
grep -Fq "exit 2" "$skill_dir/scripts/linux/install.sh"
grep -Fq "INTERNAL_MODULE_INSTALL_BLOCKED" "$skill_dir/scripts/windows/install.ps1"
grep -Fq "exit 2" "$skill_dir/scripts/windows/install.ps1"
grep -Fq "powershell -ExecutionPolicy Bypass -File" "$skill_dir/README.md"
grep -Fq "py -3 scripts\\run_closeout_sync_selftest.py" "$skill_dir/README.md"

echo "$skill_name self-test passed."
