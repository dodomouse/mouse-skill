#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
module_dir="$(cd "$script_dir/../.." && pwd)"

for relative in \
  MODULE.md README.md VERSION module.capability.json \
  scripts/policy_engine.py scripts/policy_path_security.py scripts/policy_selftest.py scripts/tool.py \
  templates/policy-request.schema.json templates/policy-decision.schema.json; do
  test -f "$module_dir/$relative" || { echo "missing $relative" >&2; exit 1; }
done

python3 "$module_dir/scripts/policy_selftest.py"
echo "wuyong-policy-enforcer macos self-test passed."
