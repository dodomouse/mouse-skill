#!/usr/bin/env bash
set -euo pipefail

state="${TMPDIR:-/tmp}/wuyong-loop-task-state.json"
rm -f "$state" "${state%.json}.md"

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
if python3 wuyong-loop-task/scripts/loop_task.py validate-contract --contract wuyong-loop-task/selftests/invalid-no-human-checkpoint.json --format json; then
  echo "FAIL invalid-no-human-checkpoint unexpectedly passed" >&2
  exit 1
fi

if python3 wuyong-loop-task/scripts/loop_task.py init-state --contract wuyong-loop-task/selftests/valid-loop-task-contract.json --output "$state" --format json; then
  echo "FAIL legacy init-state unexpectedly bypassed wizard admission" >&2
  exit 1
fi
if [[ -e "$state" ]]; then
  echo "FAIL legacy init-state created an artifact before wizard admission" >&2
  exit 1
fi

python3 -m unittest discover -s test -p 'test_loop_task_workflow_adapter.py' -v

echo "PASS wuyong-loop-task self-test"
