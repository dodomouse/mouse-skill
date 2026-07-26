#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"
contract_doc="$skill_dir/MODULE.md"
if [[ ! -f "$contract_doc" ]]; then
  contract_doc="$skill_dir/SKILL.md"
fi

python3 - "$skill_dir/scripts/tool.py" <<'PY'
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
compile(path.read_text(encoding="utf-8"), str(path), "exec")
PY

for relative in \
  "VERSION" \
  "references/schema.md"
do
  test -f "$skill_dir/$relative"
done
test -f "$contract_doc"

for needle in \
  "sequential only" \
  "one active slice at a time" \
  "auto-readonly" \
  "auto-within-contract" \
  "full-auto-playdown" \
  "code-map" \
  "interface-design" \
  "vertical-slice" \
  "test-complement" \
  "closeout-proposal" \
  "Slice Progress Ledger" \
  "profile=ultra" \
  "delegation decision" \
  "current_slice_index" \
  "total_slice_count" \
  "no automatic commit" \
  "no automatic push" \
  "no automatic knowledge write"; do
  grep -R -Fq "$needle" "$contract_doc" "$skill_dir/references/schema.md"
done

grep -Fq "allowed_files" "$contract_doc"
grep -Fq "verification_command" "$contract_doc"
grep -Fq "failed" "$skill_dir/references/schema.md"
grep -Fq "blocked" "$skill_dir/references/schema.md"
grep -Fq "unverified" "$skill_dir/references/schema.md"
grep -Fq "out_of_scope" "$skill_dir/references/schema.md"

echo "wuyong-task-playdown self-test passed."
