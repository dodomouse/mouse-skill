#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SKILL_DIR="$ROOT/wuyong-external-reference-intake"
TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/wuyong-external-reference-intake.XXXXXX")"
trap 'rm -rf "$TMP_DIR"' EXIT

for path in \
  "$SKILL_DIR/SKILL.md" \
  "$SKILL_DIR/VERSION" \
  "$SKILL_DIR/skill.capability.json" \
  "$SKILL_DIR/templates/source-card-template.md" \
  "$SKILL_DIR/templates/claim-map-template.md" \
  "$SKILL_DIR/templates/adoption-matrix-template.md" \
  "$SKILL_DIR/references/no-vendor-policy.md" \
  "$SKILL_DIR/scripts/intake_external_reference.py"; do
  test -f "$path"
done

python3 - "$SKILL_DIR/SKILL.md" <<'PY'
import re
import sys
text = open(sys.argv[1], encoding="utf-8").read()
match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
assert match, "frontmatter missing"
keys = [line.split(":", 1)[0].strip() for line in match.group(1).splitlines() if ":" in line]
assert keys == ["name", "description"], keys
assert "name: wuyong-external-reference-intake" in match.group(1)
PY

grep -q '"name": "wuyong-external-reference-intake"' "$SKILL_DIR/skill.capability.json"
grep -q '"public_entry": false' "$SKILL_DIR/skill.capability.json"
grep -q '"may_access_network": false' "$SKILL_DIR/skill.capability.json"
grep -q '"may_access_credentials": false' "$SKILL_DIR/skill.capability.json"
grep -q '"runs_commands": true' "$SKILL_DIR/skill.capability.json"
grep -q '"wuyong-external-reference-intake"' "$ROOT/wuyong-skill-versions.md"

for field in source_id title source_type author_or_org published_at retrieved_at source_location access_status copyright_policy trust_level freshness primary_source_status bias_or_interest no_vendor_decision; do
  grep -q "$field" "$SKILL_DIR/templates/source-card-template.md"
done
for field in claim_id claim_summary source_evidence_summary claim_type confidence requires_external_verification related_aiskill_capability adoption_candidate; do
  grep -q "$field" "$SKILL_DIR/templates/claim-map-template.md"
done
for field in source_idea existing_aiskill_coverage decision target_files required_tests risk no_vendor_notes; do
  grep -q "$field" "$SKILL_DIR/templates/adoption-matrix-template.md"
done

python3 "$SKILL_DIR/scripts/intake_external_reference.py" "$SKILL_DIR/selftests/article-workflow-assets.fixture.md" | grep -q "Source Card"
python3 "$SKILL_DIR/scripts/intake_external_reference.py" "$SKILL_DIR/selftests/verification-skills.fixture.md" | grep -q "Adoption Matrix"
python3 "$SKILL_DIR/scripts/intake_external_reference.py" "$SKILL_DIR/selftests/inaccessible-webpage.fixture.md" | grep -q "status: unverified"

set +e
python3 "$SKILL_DIR/scripts/intake_external_reference.py" "$SKILL_DIR/selftests/vendor-violation.fixture.md" >"$TMP_DIR/vendor.out"
code=$?
set -e
test "$code" -eq 2
grep -q "blocked-no-vendor" "$TMP_DIR/vendor.out"

echo "PASS wuyong-external-reference-intake self-test"
