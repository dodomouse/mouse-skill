$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Get-Command py -ErrorAction SilentlyContinue
[string[]]$pythonPrefix = @("-3")
if (-not $python) {
    $python = Get-Command python3 -ErrorAction SilentlyContinue
    $pythonPrefix = @()
}
if (-not $python) {
    $python = Get-Command python -ErrorAction SilentlyContinue
    $pythonPrefix = @()
}
if (-not $python) {
    '{"status":"FAIL","coverage_complete":false,"required_checks_complete":false,"skipped_checks":[],"detail":"Python 3 is required"}'
    exit 1
}
$runner = @'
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
'@
$encodedRunner = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($runner))
$bootstrap = "import base64;exec(base64.b64decode('$encodedRunner'))"
& $python.Source @pythonPrefix -X utf8 -B -c $bootstrap $scriptDir @args
exit $LASTEXITCODE
