#!/usr/bin/env bash
set -euo pipefail

state="${TMPDIR:-/tmp}/wuyong-loop-task-state.json"
plan_dir="${TMPDIR:-/tmp}/wuyong-loop-task-plan"
evaluation="${TMPDIR:-/tmp}/wuyong-loop-task-evaluation.json"
rm -f "$state" "$evaluation" "${state%.json}.md"
rm -rf "$plan_dir"

python3 wuyong-loop-task/scripts/loop_task.py validate-contract --contract wuyong-loop-task/selftests/valid-loop-task-contract.json --format json

if python3 wuyong-loop-task/scripts/loop_task.py validate-contract --contract wuyong-loop-task/selftests/invalid-no-evaluator.json --format json; then
  echo "FAIL invalid-no-evaluator unexpectedly passed" >&2
  exit 1
fi
if python3 wuyong-loop-task/scripts/loop_task.py validate-contract --contract wuyong-loop-task/selftests/invalid-auto-execution.json --format json; then
  echo "FAIL invalid-auto-execution unexpectedly passed" >&2
  exit 1
fi
if python3 wuyong-loop-task/scripts/loop_task.py validate-contract --contract wuyong-loop-task/selftests/invalid-no-budget.json --format json; then
  echo "FAIL invalid-no-budget unexpectedly passed" >&2
  exit 1
fi

python3 wuyong-loop-task/scripts/loop_task.py init-state --contract wuyong-loop-task/selftests/valid-loop-task-contract.json --output "$state" --format json
python3 wuyong-loop-task/scripts/loop_task.py plan-next --contract wuyong-loop-task/selftests/valid-loop-task-contract.json --state "$state" --output-dir "$plan_dir" --format json
python3 wuyong-loop-task/scripts/loop_task.py validate-worker-result --contract wuyong-loop-task/selftests/valid-loop-task-contract.json --state "$state" --result wuyong-loop-task/selftests/valid-worker-result.json --format json

if python3 wuyong-loop-task/scripts/loop_task.py validate-worker-result --contract wuyong-loop-task/selftests/valid-loop-task-contract.json --state "$state" --result wuyong-loop-task/selftests/invalid-worker-self-graded-done.json --format json; then
  echo "FAIL invalid-worker-self-graded-done unexpectedly passed" >&2
  exit 1
fi

python3 wuyong-loop-task/scripts/loop_task.py evaluate-iteration --contract wuyong-loop-task/selftests/valid-loop-task-contract.json --state "$state" --result wuyong-loop-task/selftests/valid-worker-result.json --output "$evaluation" --format json
python3 wuyong-loop-task/scripts/loop_task.py status --state "$state" --format json

echo "PASS wuyong-loop-task self-test"
