#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"
tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT

assert_command_contains() {
  local expected="$1"
  shift
  local output_file="$tmpdir/assert-output.txt"
  "$@" >"$output_file"
  grep -Fq "$expected" "$output_file"
}

for relative in \
  MODULE.md VERSION README.md references/README.md templates/README.md \
  scripts/tool.py scripts/install.sh scripts/install.ps1 scripts/self-test.sh scripts/self-test.ps1 \
  scripts/macos/install.sh scripts/macos/self-test.sh scripts/linux/install.sh scripts/linux/self-test.sh \
  scripts/windows/install.ps1 scripts/windows/self-test.ps1
do
  test -f "$skill_dir/$relative"
done

grep -Eq "^name:[[:space:]]+wuyong-task-context[[:space:]]*$" "$skill_dir/MODULE.md"
grep -Fq "核心约束" "$skill_dir/MODULE.md"
grep -Fq "标准流程" "$skill_dir/MODULE.md"
grep -Fq "TASK_CONTEXT_ROOT" "$skill_dir/MODULE.md"
grep -Fq "wuyong-context-task" "$skill_dir/MODULE.md"
grep -Fq '$env:USERPROFILE' "$skill_dir/MODULE.md"
grep -Fq '$env:CODEX_HOME' "$skill_dir/MODULE.md"
grep -Fq '$env:USERPROFILE' "$skill_dir/scripts/windows/install.ps1"
grep -Fq '$HOME' "$skill_dir/scripts/windows/install.ps1"
grep -Fq "Habit Re-Entry Gate" "$skill_dir/references/resume-protocol.md"
grep -Fq "self-improving" "$skill_dir/MODULE.md"
grep -Fq "forbidden_loads" "$skill_dir/scripts/tool.py"

contract="$tmpdir/contract.json"
python3 - "$contract" "$tmpdir/context" "$tmpdir/artifacts" "$tmpdir/knowledge" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
data = {
    "task_context_root_authorized": True,
    "identity": {"project_slug": "synthetic", "task_title": "Synthetic task", "task_goal": "Validate task context."},
    "safety_boundary": {"sensitive_material_risk": "none", "secret_risk": "none", "unauthorized_write_risk": "none"},
    "roots": {"context_root": sys.argv[2], "artifact_root": sys.argv[3], "knowledge_root": sys.argv[4]},
    "path_contract": {"allowed_paths": [str(path.parent)], "no_touch_paths": [], "target_platform": "macOS"},
    "wizard_state": {
        "active_route_id": "small-task",
        "execution_mode": "lite",
        "habit_mode": "wuyong-habit-lite",
        "required_route_skills": ["wuyong-habit-lite", "wuyong-correction-memory", "wuyong-task-context"],
        "active_route_skills": ["wuyong-habit-lite", "wuyong-correction-memory", "wuyong-task-context"]
    }
}
path.write_text(json.dumps(data), encoding="utf-8")
PY

export WUYONG_TASK_CONTEXT_ROOT="$tmpdir/task-context"
export CODEX_HOME="$tmpdir/codex-home"
export WUYONG_TASK_CONTEXT_LEGACY_COMPAT=1
python3 "$skill_dir/scripts/tool.py" init-root >/dev/null
created="$(python3 "$skill_dir/scripts/tool.py" create --contract "$contract")"
task_no="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["global_task_no"])' <<<"$created")"
run_id="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["run_id"])' <<<"$created")"
assert_command_contains "\"global_task_no\": \"$task_no\"" python3 "$skill_dir/scripts/tool.py" list --format json
assert_command_contains "\"resume_load_plan\"" python3 "$skill_dir/scripts/tool.py" show "$task_no"
python3 "$skill_dir/scripts/tool.py" release-lease "$task_no" --run-id "$run_id" >/dev/null
assert_command_contains "\"guard_status\": \"blocked_until_resume_gate\"" python3 "$skill_dir/scripts/tool.py" preflight "$task_no" --action "restart autotest"
assert_command_contains "\"self_improving_preflight\"" python3 "$skill_dir/scripts/tool.py" preflight "$task_no" --action "restart autotest"
run_id="$(python3 "$skill_dir/scripts/tool.py" show "$task_no" | python3 -c 'import json,sys; print(json.load(sys.stdin)["latest_run_id"])')"
assert_command_contains "\"complete\": true" python3 "$skill_dir/scripts/tool.py" root-defaults
assert_command_contains "\"scope\": \"runtime_roots\"" python3 "$skill_dir/scripts/tool.py" show
python3 "$skill_dir/scripts/tool.py" checkpoint "$task_no" --run-id "$run_id" --message ok >/dev/null
python3 "$skill_dir/scripts/tool.py" closeout "$task_no" --run-id "$run_id" >/dev/null
assert_command_contains "使用 \$wuyong-task-wizard $task_no" python3 "$skill_dir/scripts/tool.py" print-footer "$task_no"
assert_command_contains "当前系统时间：" python3 "$skill_dir/scripts/tool.py" print-footer "$task_no"
assert_command_contains "\"status\": \"deleted\"" python3 "$skill_dir/scripts/tool.py" delete "$task_no"
assert_command_contains "\"status\": \"restored\"" python3 "$skill_dir/scripts/tool.py" restore "${task_no#0}"
python3 "$skill_dir/scripts/tool.py" validate "$task_no" >/dev/null

echo "wuyong-task-context self-test passed."
