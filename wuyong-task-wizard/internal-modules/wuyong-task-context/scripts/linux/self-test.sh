#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
module_dir="$(cd "$script_dir/../.." && pwd)"
repo_root="$(cd "$module_dir/../../.." && pwd)"

for relative in \
  MODULE.md VERSION module.capability.json scripts/tool.py scripts/project_context_snapshot.py \
  scripts/secure_control_file.py scripts/resume_load_plan.py templates/resume-load-plan.schema.json; do
  test -f "$module_dir/$relative"
done
grep -Fq "INTERNAL_MODULE_INSTALL_BLOCKED" "$module_dir/scripts/install.sh"
python3 "$module_dir/scripts/resume_load_plan_selftest.py"
source_output="$(python3 "$repo_root/scripts/run_task_context_selftest.py.source")"
compatibility_output="$(python3 "$repo_root/scripts/run_task_context_selftest.py")"
test "$source_output" = "$compatibility_output"
printf '%s\n' "$source_output"
echo pass
