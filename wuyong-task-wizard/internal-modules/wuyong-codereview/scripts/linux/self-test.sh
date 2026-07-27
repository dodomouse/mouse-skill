#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"
skill_name="$(basename "$skill_dir")"

required_files=(
  "MODULE.md"
  "VERSION"
  "README.md"
  "module.capability.json"
  "agents/openai.yaml"
  "references/README.md"
  "references/senior-global-code-review.md"
  "scripts/install.sh"
  "scripts/install.ps1"
  "scripts/code_map_review_context.py"
  "scripts/codex_review.py"
  "scripts/task_scope_review.py"
  "scripts/self-test.sh"
  "scripts/self-test.ps1"
  "scripts/macos/install.sh"
  "scripts/macos/self-test.sh"
  "scripts/linux/install.sh"
  "scripts/linux/self-test.sh"
  "scripts/windows/install.ps1"
  "scripts/windows/self-test.ps1"
  "templates/task-scope-review.schema.json"
)

for relative in "${required_files[@]}"; do
  test -f "$skill_dir/$relative"
done

test -s "$skill_dir/VERSION"
grep -Eq "^name:[[:space:]]+$skill_name[[:space:]]*$" "$skill_dir/MODULE.md"
grep -Eq "^description:[[:space:]]+.+$" "$skill_dir/MODULE.md"

patterns=(
  "Knowledge Preflight"
  "knowledgeUsageLedger"
  "knowledgeContributionProposals"
  "proposal-only"
  "CONFIRMED"
  "LIKELY_RISK"
  "INCONCLUSIVE"
  "NOT_APPLICABLE"
  "impactSurface"
  "evidenceChain"
  "stateWrites"
  "downstreamConsumers"
  "AISKILL_CODEX_REVIEW_YOLO"
  "accepted/actionable"
  "select_target"
  "Code Map Review Context"
  "code_map_status"
  "Task/Scope Compliance"
  "finding_type"
  "acceptance_missing"
  "acceptance_partial"
  "implementation_mismatch"
  "unrequested_behavior"
  "unrequested_refactor"
  "unrequested_dependency_change"
  "unrequested_build_or_config_change"
  "changed_file_without_acceptance_mapping"
  "out_of_scope_change"
)

for pattern in "${patterns[@]}"; do
  if ! grep -R -Fq "$pattern" "$skill_dir/MODULE.md" "$skill_dir/README.md" "$skill_dir/references" "$skill_dir/scripts/codex_review.py" "$skill_dir/scripts/task_scope_review.py" "$skill_dir/templates/task-scope-review.schema.json"; then
    echo "Missing required pattern for $skill_name: $pattern" >&2
    exit 1
  fi
done

python3 - "$skill_dir/module.capability.json" <<'PY'
import json
import sys
from pathlib import Path

capability = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
expected = {"explicit-review", "high-risk-review", "publish"}
for field in ("wizard_branches",):
    actual = set(capability["routing"][field])
    if actual != expected:
        raise SystemExit(f"{field} must be {sorted(expected)}, found {sorted(actual)}")
actual = set(capability["scheduling"]["menu_branches"])
if actual != expected:
    raise SystemExit(
        f"scheduling.menu_branches must be {sorted(expected)}, found {sorted(actual)}"
    )
when_to_use = capability["scheduling"]["when_to_use"]
if len(when_to_use) != 3:
    raise SystemExit(f"scheduling.when_to_use must contain exactly 3 scoped entries, found {len(when_to_use)}")
joined = "\n".join(when_to_use)
for marker in ("diff", "high-risk review", "publish"):
    if marker not in joined:
        raise SystemExit(f"scheduling.when_to_use missing scoped marker: {marker}")
PY

repo_root="$(cd "$skill_dir/../../.." && pwd)"
python3 "$repo_root/scripts/run_codereview_selftest.py"
python3 "$repo_root/scripts/run_codereview_code_map_integration_selftest.py"
python3 "$repo_root/scripts/run_task_compliance_review_selftest.py"

echo "$skill_name self-test passed."
