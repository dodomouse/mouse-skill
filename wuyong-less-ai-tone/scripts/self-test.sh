#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python_cmd=()
for candidate in python3 python py; do
    if ! command -v "$candidate" >/dev/null 2>&1; then continue; fi
    if [[ "$candidate" == py ]]; then
        if "$candidate" -3 -c 'import sys; raise SystemExit(sys.version_info[0] != 3)' >/dev/null 2>&1; then
            python_cmd=("$candidate" -3)
            break
        fi
    elif "$candidate" -c 'import sys; raise SystemExit(sys.version_info[0] != 3)' >/dev/null 2>&1; then
        python_cmd=("$candidate")
        break
    fi
done
if [[ ${#python_cmd[@]} -eq 0 ]]; then
    printf '%s\n' '{"status":"FAIL","coverage_complete":false,"required_checks_complete":false,"skipped_checks":[],"detail":"Python 3 is required"}'
    exit 1
fi
read -r -d '' runner <<'PYTHON' || true
import json
from pathlib import Path
import re
import subprocess
import sys

root = Path(sys.argv[1])
checks = []
skipped = []
for name in ("selftest.py", "lieflat_selftest.py", "english_selftest.py", "guide_sources_selftest.py",
             "zh_operations_selftest.py", "en_operations_selftest.py", "lieflat_operations_selftest.py", "pipeline_selftest.py"):
    try:
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(root / name), *sys.argv[2:]],
            capture_output=True, encoding="utf-8", errors="replace", timeout=120,
        )
        output = result.stdout + result.stderr
        if output:
            print(output, file=sys.stderr, end="" if output.endswith("\n") else "\n")
        summaries = re.findall(
            r"^(?:OK|FAILED)[ \t]+\([^()\r\n]*\bskipped=(\d+)[^()\r\n]*\)[ \t]*$",
            output, re.MULTILINE,
        )
        skip_count = int(summaries[-1]) if summaries else 0
        if skip_count:
            skipped.append(f"{name}:unittest-skipped={skip_count}")
        checks.append({"name": name, "returncode": result.returncode,
                       "status": "PASS" if result.returncode == 0 else "FAIL",
                       "skipped_count": skip_count})
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(str(exc), file=sys.stderr)
        checks.append({"name": name, "returncode": 1, "status": "FAIL",
                       "skipped_count": 0, "detail": str(exc)})
failed = any(check["returncode"] != 0 for check in checks)
complete = not failed and not skipped and len(checks) == 8
print(json.dumps({"status": "FAIL" if failed else ("PARTIAL" if skipped else "PASS"),
                  "coverage_complete": complete,
                  "required_checks_complete": complete,
                  "skipped_checks": skipped, "checks": checks}, ensure_ascii=False))
sys.exit(1 if failed else 0)
PYTHON
exec "${python_cmd[@]}" -X utf8 -B -c "$runner" "$script_dir" "$@"
