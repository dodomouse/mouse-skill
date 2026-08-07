#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"
repo_dir="$(cd "$skill_dir/.." && pwd)"

python3 "$skill_dir/scripts/workflow_runtime_selftest.py"
echo "PASS: wuyong-workflow-runtime deterministic self-test"
