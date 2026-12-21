$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$target = Join-Path (Join-Path $scriptDir "windows") "install.ps1"
if (-not (Test-Path -LiteralPath $target -PathType Leaf)) {
    throw "Missing Windows install entry: $target"
}
& $target @args
exit $LASTEXITCODE
