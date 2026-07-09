$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$target = Join-Path (Join-Path $scriptDir "windows") "self-test.ps1"
if (-not (Test-Path -LiteralPath $target)) {
  throw "Missing Windows self-test script: $target"
}
& $target @args
