$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$target = Join-Path (Split-Path -Parent $scriptDir) "self-test.ps1"
if (-not (Test-Path -LiteralPath $target -PathType Leaf)) {
    throw "Missing code-review self-test: $target"
}
& $target @args
exit $LASTEXITCODE
