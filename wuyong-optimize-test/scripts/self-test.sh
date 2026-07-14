#!/usr/bin/env bash
set -euo pipefail

tmp_root="$(mktemp -d "${TMPDIR:-/tmp}/wuyong-optimize-test.XXXXXX")"
trap 'rm -rf "$tmp_root"' EXIT

project_root="$tmp_root/sample-project"
mkdir -p "$project_root/src/auth"
printf '# Sample Project\n' > "$project_root/README.md"

python3 wuyong-optimize-test/scripts/optimize_test.py init \
  --implementation-root "$project_root" \
  --project-slug sample-project \
  --initialize-test-root \
  --policy-decision allow \
  --slice-type test-complement \
  --format json > "$tmp_root/init.json"

test -d "$project_root/test"
test -f "$project_root/test/README.md"
test -f "$project_root/test/test-manifest.json"

if python3 wuyong-optimize-test/scripts/optimize_test.py check \
  --implementation-root "$project_root" \
  --changed-files-json '["src/auth/login.py"]' \
  --test-files-json '[]' \
  --format json > "$tmp_root/missing-test.json"; then
  echo "FAIL behavior code change without test unexpectedly passed" >&2
  exit 1
fi

python3 - <<'PY' "$tmp_root/missing-test.json"
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert payload["status"] == "fail"
assert payload["behavior_change_detected"] is True
assert payload["changed_code_files"] == ["src/auth/login.py"]
assert payload["actual_test_updates"] == []
assert "missing_test_cochange" in payload["gaps"]
PY

python3 wuyong-optimize-test/scripts/optimize_test.py check \
  --implementation-root "$project_root" \
  --changed-files-json '["src/auth/login.py"]' \
  --test-files-json '["test/unit/login_test.py"]' \
  --test-mapping-json '[{"source_file":"src/auth/login.py","test_files":["test/unit/login_test.py"],"case_type":"regression","acceptance":["negative invalid login is rejected"]}]' \
  --format json > "$tmp_root/with-test.json"

python3 - <<'PY' "$tmp_root/with-test.json"
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert payload["status"] == "cochange_present"
assert payload["status"] != "pass"
assert payload["verification_status"] == "needs_verification"
assert payload["source_test_mappings"][0]["source_file"] == "src/auth/login.py"
PY

python3 wuyong-optimize-test/scripts/optimize_test.py check \
  --implementation-root "$project_root" \
  --changed-files-json '["src/user.py"]' \
  --test-files-json '["test/unit/superuser_test.py"]' \
  --format json > "$tmp_root/heuristic-mapping.json"

python3 - <<'PY' "$tmp_root/heuristic-mapping.json"
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert payload["status"] == "conditional-pending"
assert "heuristic_mapping_requires_confirmation" in payload["gaps"]
assert payload["mapping_confirmation_required"] is True
PY

if python3 wuyong-optimize-test/scripts/optimize_test.py check \
  --implementation-root "$project_root" \
  --changed-files-json '["src/payments/charge.py"]' \
  --test-files-json '[]' \
  --test-mapping-json '[{"source_file":"src/payments/charge.py","test_files":["test/unit/charge_test.py"],"case_type":"regression"}]' \
  --format json > "$tmp_root/explicit-mapping-missing-actual.json"; then
  echo "FAIL explicit mapping created a non-actual test update" >&2
  exit 1
fi

python3 - <<'PY' "$tmp_root/explicit-mapping-missing-actual.json"
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert payload["status"] == "fail"
assert payload["actual_test_updates"] == []
assert payload["mapped_tests_not_in_actual_test_updates"] == ["test/unit/charge_test.py"]
assert "mapped_test_not_in_actual_test_updates" in payload["gaps"]
assert "missing_test_cochange" in payload["gaps"]
PY

python3 wuyong-optimize-test/scripts/optimize_test.py check \
  --implementation-root "$project_root" \
  --changed-files-json '["src/payments/charge.py"]' \
  --test-files-json '["test/unit/charge_test.py"]' \
  --test-mapping-json '[{"source_file":"src/payments/charge.py","test_files":["test/unit/charge_test.py"],"case_type":"regression"}]' \
  --format json > "$tmp_root/explicit-mapping.json"

python3 - <<'PY' "$tmp_root/explicit-mapping.json"
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert payload["status"] == "cochange_present"
assert payload["actual_test_updates"] == ["test/unit/charge_test.py"]
assert payload["source_test_mappings"][0]["mapping_source"] == "explicit"
assert payload["missing_source_mappings"] == []
PY

if python3 wuyong-optimize-test/scripts/optimize_test.py check \
  --implementation-root "$project_root" \
  --changed-files-json '["src/a.py", "src/b.py", "src/c.py"]' \
  --test-files-json '["test/unit/a_test.py"]' \
  --format json > "$tmp_root/missing-source-mapping.json"; then
  echo "FAIL multiple behavior files with only one mapped test unexpectedly passed" >&2
  exit 1
fi

python3 - <<'PY' "$tmp_root/missing-source-mapping.json"
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert payload["status"] == "fail"
assert "missing_source_test_mapping" in payload["gaps"]
assert payload["missing_source_mappings"] == ["src/b.py", "src/c.py"]
PY

python3 wuyong-optimize-test/scripts/optimize_test.py check \
  --implementation-root "$project_root" \
  --changed-files-json '["src/auth/login.py", "package.json"]' \
  --test-files-json '["test/unit/login_test.py"]' \
  --test-mapping-json '[{"source_file":"src/auth/login.py","test_files":["test/unit/login_test.py"],"case_type":"regression","acceptance":["negative invalid login is rejected"]}]' \
  --format json > "$tmp_root/needs-classification.json"

python3 - <<'PY' "$tmp_root/needs-classification.json"
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert payload["status"] == "conditional-pending"
assert payload["needs_classification"] == ["package.json"]
assert "needs_classification" in payload["gaps"]
PY

mkdir -p "$project_root/test/unit"
printf 'def test_login_contract():\n    assert True\n' > "$project_root/test/unit/login_test.py"

if python3 wuyong-optimize-test/scripts/optimize_test.py check \
  --implementation-root "$project_root" \
  --changed-files-json '["src/auth/login.py", "package.json"]' \
  --test-files-json '["test/unit/login_test.py"]' \
  --test-mapping-json '[{"source_file":"src/auth/login.py","test_files":["test/unit/login_test.py"],"case_type":"regression","acceptance":["negative invalid login is rejected"]}]' \
  --strict \
  --format json > "$tmp_root/needs-classification-strict.json"; then
  echo "FAIL conditional-pending unexpectedly passed in strict mode" >&2
  exit 1
fi

python3 - <<'PY' "$tmp_root/needs-classification-strict.json"
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert payload["status"] == "conditional-pending"
assert payload["needs_classification"] == ["package.json"]
PY

python3 wuyong-optimize-test/scripts/optimize_test.py check \
  --implementation-root "$project_root" \
  --changed-files-json '["README.md", "docs/usage.md"]' \
  --test-files-json '[]' \
  --format json > "$tmp_root/docs-only.json"

python3 - <<'PY' "$tmp_root/docs-only.json"
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert payload["status"] == "not-applicable"
assert payload["behavior_change_detected"] is False
assert payload["gaps"] == []
PY

cat > "$tmp_root/slice-contract.json" <<'JSON'
{
  "slice_id": "slice-001",
  "verification_command": "python -m pytest test/unit/login_test.py"
}
JSON

python3 wuyong-optimize-test/scripts/optimize_test.py plan \
  --implementation-root "$project_root" \
  --changed-files-json '["src/auth/login.py"]' \
  --slice-contract "$tmp_root/slice-contract.json" \
  --format json > "$tmp_root/plan.json"

python3 - <<'PY' "$tmp_root/plan.json"
import json
import sys
from pathlib import Path

plan = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert plan["slice_id"] == "slice-001"
assert plan["expected_test_updates"] == ["test/regression/login_test.py"]
PY

if python3 wuyong-optimize-test/scripts/optimize_test.py check \
  --implementation-root "$project_root" \
  --changed-files-json '["src/auth/login.py"]' \
  --test-files-json '["tests/login_test.py"]' \
  --format json > "$tmp_root/outside-test-root.json"; then
  echo "FAIL test outside test/ unexpectedly passed" >&2
  exit 1
fi

python3 - <<'PY' "$tmp_root/outside-test-root.json"
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert payload["status"] == "fail"
assert payload["actual_test_updates"] == ["tests/login_test.py"]
assert "test_outside_project_test_root" in payload["gaps"]
PY

if python3 wuyong-optimize-test/scripts/optimize_test.py check \
  --implementation-root "$project_root" \
  --changed-files-json '["src/auth/login.py"]' \
  --test-files-json '["test/../src/fake_test.py"]' \
  --format json > "$tmp_root/parent-path.json"; then
  echo "FAIL parent path traversal unexpectedly passed" >&2
  exit 1
fi

if python3 wuyong-optimize-test/scripts/optimize_test.py record \
  --implementation-root "$project_root" \
  --case-id empty-evidence \
  --source-files src/auth/login.py \
  --test-files test/unit/login_test.py \
  --command "python -m pytest test/unit/login_test.py" \
  --result pass \
  --format json > "$tmp_root/empty-evidence-record.json"; then
  echo "FAIL pass record without evidence unexpectedly passed" >&2
  exit 1
fi

python3 - <<'PY' "$tmp_root/empty-evidence-record.json"
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert payload["status"] == "unverified"
assert "missing_or_invalid_artifact_evidence" in payload["gaps"]
PY

if python3 wuyong-optimize-test/scripts/optimize_test.py init \
  --implementation-root "$tmp_root/missing/project" \
  --project-slug missing-project \
  --initialize-test-root \
  --policy-decision allow \
  --slice-type test-complement \
  --format json > "$tmp_root/missing-root-init.json"; then
  echo "FAIL missing implementation root unexpectedly passed" >&2
  exit 1
fi

if python3 wuyong-optimize-test/scripts/optimize_test.py record \
  --implementation-root "$project_root" \
  --case-id waived-login-001 \
  --source-files src/auth/login.py \
  --test-files test/unit/login_test.py \
  --command "" \
  --result waived_by_user \
  --format json > "$tmp_root/waived-record-missing-scope.json"; then
  echo "FAIL waiver without scope unexpectedly passed" >&2
  exit 1
fi

python3 - <<'PY' "$tmp_root/waived-record-missing-scope.json"
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert payload["status"] == "blocked"
assert "missing_waived_scope" in payload["gaps"]
assert "missing_waiver_reason" in payload["gaps"]
assert "missing_user_waiver_confirmation" in payload["gaps"]
PY

python3 wuyong-optimize-test/scripts/optimize_test.py record \
  --implementation-root "$project_root" \
  --case-id waived-login-001 \
  --source-files src/auth/login.py \
  --test-files test/unit/login_test.py \
  --command "" \
  --result waived_by_user \
  --waived-scope src/auth/login.py \
  --waiver-reason "user accepted risk for this regression scope" \
  --user-waiver-confirmed \
  --format json > "$tmp_root/waived-record.json"

python3 - <<'PY' "$tmp_root/waived-record.json"
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert payload["status"] == "recorded"
assert payload["case_result"] == "waived_by_user"
assert payload["case"]["last_result"] == "waived_by_user"
assert payload["case"]["fully_verified"] is False
PY

python3 wuyong-optimize-test/scripts/optimize_test.py record \
  --implementation-root "$project_root" \
  --case-id regression-login-001 \
  --source-files src/auth/login.py \
  --test-files test/unit/login_test.py \
  --command "python -m pytest test/unit/login_test.py" \
  --result pass \
  --evidence codex_artifact/sample/test-output.txt \
  --format json > "$tmp_root/record.json"

python3 - <<'PY' "$tmp_root/record.json"
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert payload["status"] == "recorded"
assert payload["case_result"] == "pass"
assert payload["case"]["last_result"] == "pass"
PY

python3 wuyong-optimize-test/scripts/run_case_matrix.py --format json > "$tmp_root/case-matrix.json"
python3 scripts/run_optimize_test_gate_selftest.py > "$tmp_root/gate-table.json"

python3 - <<'PY' "$project_root/test/test-manifest.json"
import json
import sys
from pathlib import Path

manifest = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
cases = {case["case_id"]: case for case in manifest["cases"]}
case = cases["regression-login-001"]
assert manifest["schema_version"] == "1.1"
assert manifest["test_root"] == "test"
assert manifest["canonical_test_root"] == "test"
assert manifest["execution_test_locations"][0]["status"] == "canonical"
assert case["case_id"] == "regression-login-001"
assert case["test_files"] == ["test/unit/login_test.py"]
assert case["last_result"] == "pass"
assert cases["waived-login-001"]["last_result"] == "waived_by_user"
assert cases["waived-login-001"]["waived_scope"] == ["src/auth/login.py"]
assert cases["waived-login-001"]["fully_verified"] is False
PY

echo "PASS wuyong-optimize-test self-test"
