$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$target = Join-Path (Join-Path $scriptDir "windows") "self-test.ps1"
if (-not (Test-Path $target)) { throw "Missing Windows platform script: $target" }
& $target @args
