$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$target = Join-Path (Join-Path $scriptDir "windows") "self-test.ps1"
if (-not (Test-Path -LiteralPath $target)) {
  throw "Missing Windows self-test script: $target"
}
& $target @args
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
py -3 (Join-Path $scriptDir "chrome_conservative_gate_selftest.py")
