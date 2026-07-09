#!/usr/bin/env bash
set -euo pipefail

skill_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

for path in \
  "$skill_dir/MODULE.md" \
  "$skill_dir/VERSION" \
  "$skill_dir/README.md" \
  "$skill_dir/references/README.md" \
  "$skill_dir/templates/README.md" \
  "$skill_dir/templates/frontend-business-semantics-report-template.md" \
  "$skill_dir/templates/control-semantics-table-template.md" \
  "$skill_dir/templates/manual-testcase-mapping-template.md" \
  "$skill_dir/templates/click-path-model-template.md"; do
  if [[ ! -f "$path" ]]; then
    echo "missing required file: $path" >&2
    exit 1
  fi
done

grep -q "wuyong-frontend-business-map" "$skill_dir/MODULE.md"
grep -q "Control Semantics Table" "$skill_dir/templates/control-semantics-table-template.md"
grep -q "Click Path Model" "$skill_dir/templates/click-path-model-template.md"
echo "wuyong-frontend-business-map self-test passed."
