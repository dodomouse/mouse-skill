#!/usr/bin/env bash
set -euo pipefail

module_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
failure_code=0
skipped_checks=()

selftests=(
  "$module_dir/selftests/test_diagram_renderer.py"
  "$module_dir/selftests/test_diagram_validator.py"
  "$module_dir/selftests/test_diagram_patcher.py"
  "$module_dir/selftests/test_archify_provider_hub_contract.py"
  "$module_dir/selftests/test_bundled_archify_entrypoint.py"
  "$module_dir/selftests/test_run_bundled_archify.py"
)
for selftest in "${selftests[@]}"; do
  set +e
  output="$(python3 -X utf8 -B "$selftest" 2>&1)"
  child_exit=$?
  set -e
  printf '%s\n' "$output"
  if (( child_exit != 0 )); then
    failure_code=$child_exit
    break
  fi
  if printf '%s\n' "$output" | grep -Eiq '\.\.\.[[:space:]]+skipped([[:space:]]|$)|skipped=[1-9][0-9]*|^[[:space:]]*SKIP([[:space:]:]|$)|\[healthcheck\]\[skip\]|status[[:space:]]*[:=][[:space:]]*skip'; then
    skipped_checks+=("$(basename "$selftest"):unclassified-required-skip")
  fi
done

status="PASS"
coverage_complete=true
required_checks_complete=true
if (( failure_code != 0 )); then
  status="FAIL"
  coverage_complete=false
  required_checks_complete=false
elif (( ${#skipped_checks[@]} != 0 )); then
  status="UNVERIFIED"
  coverage_complete=false
  required_checks_complete=false
fi

report_args=("$status" "$coverage_complete" "$required_checks_complete")
if (( ${#skipped_checks[@]} != 0 )); then
  report_args+=("${skipped_checks[@]}")
fi

python3 - "${report_args[@]}" <<'PY'
import json
import sys

print(
    json.dumps(
        {
            "status": sys.argv[1],
            "coverage_complete": sys.argv[2] == "true",
            "required_checks_complete": sys.argv[3] == "true",
            "skipped_checks": sys.argv[4:],
        },
        sort_keys=True,
    )
)
PY

if (( failure_code != 0 )); then
  exit "$failure_code"
fi
if [[ "$status" == "PASS" ]]; then
  echo "PASS wuyong-diagram-designer self-test"
fi
