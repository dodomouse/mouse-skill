#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"

required_files=(
  "SKILL.md"
  "VERSION"
  "README.md"
  "references/routing-matrix.md"
  "references/internal-skill-coverage.md"
  "templates/task-wizard-output-template.md"
  "scripts/install.sh"
  "scripts/self-test.sh"
)

for relative in "${required_files[@]}"; do
  test -f "$skill_dir/$relative"
done

grep -Eq "^name:[[:space:]]+wuyong-task-wizard[[:space:]]*$" "$skill_dir/SKILL.md"
grep -Fq "public_menu_count: 0" "$skill_dir/SKILL.md"
grep -Fq "selected_route_source" "$skill_dir/SKILL.md"
grep -Fq "not_applicable_menu_removed" "$skill_dir/SKILL.md"
grep -Fq "explicit optional gate" "$skill_dir/SKILL.md"
grep -Fq "default_method_provider: native-codex" "$skill_dir/SKILL.md"
grep -Fq "Direct Execution：默认路径" "$skill_dir/SKILL.md"
grep -Fq "Managed Workflow：按需路径" "$skill_dir/SKILL.md"
grep -Fq "结果" "$skill_dir/templates/task-wizard-output-template.md"
grep -Fq "主要修改" "$skill_dir/templates/task-wizard-output-template.md"
grep -Fq "Verification Gate" "$skill_dir/templates/task-wizard-output-template.md"
grep -Fq "验证结果" "$skill_dir/templates/task-wizard-output-template.md"
grep -Fq "剩余风险（仅存在时）" "$skill_dir/templates/task-wizard-output-template.md"

for item in \
  "healthcheck-slice" \
  "bugfix-slice" \
  "readonly-analysis-slice" \
  "vertical-slice" \
  "playdown-plan-slice" \
  "takeover-readonly-slice"; do
  if ! grep -Fq "$item" "$skill_dir/SKILL.md" "$skill_dir/references/routing-matrix.md"; then
    echo "missing route template marker: $item" >&2
    exit 1
  fi
done

removed_menu_markers=(
  "1. 健康检查"
  "2. 修 bug"
  "4. 开发小项目 / 小任务"
  "5. 开发大项目 / 长任务"
)
removed_project_marker="7. ""创建 agent ""友好的新项目"
removed_publish_marker="8. ""提交并 push ""当前工程与知识库"
removed_eight_menu_marker="主菜单固定为 ""8 ""项"
for forbidden in "${removed_menu_markers[@]}" "$removed_project_marker" "$removed_publish_marker" "$removed_eight_menu_marker"; do
  if grep -Fq "$forbidden" "$skill_dir/SKILL.md"; then
    echo "forbidden menu marker remains: $forbidden" >&2
    exit 1
  fi
done

grep -Fq "Direct Execution" "$skill_dir/references/routing-matrix.md"
grep -Fq "Managed Workflow" "$skill_dir/references/routing-matrix.md"
grep -Fq "native-primary" "$skill_dir/references/routing-matrix.md"
grep -Fq "public_menu_count: 0" "$skill_dir/references/routing-matrix.md"
grep -Fq "bugfix-slice" "$skill_dir/references/routing-matrix.md"
grep -Fq "readonly-analysis-slice" "$skill_dir/references/routing-matrix.md"
grep -Fq "playdown-plan-slice" "$skill_dir/references/routing-matrix.md"
grep -Fq "wuyong-slice-contract" "$skill_dir/references/internal-skill-coverage.md"

python3 "$skill_dir/internal-modules/wuyong-external-capability-adapter/scripts/self-test.py" >/dev/null

echo "wuyong-task-wizard self-test passed."
