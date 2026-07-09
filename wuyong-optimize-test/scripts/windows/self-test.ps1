$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$shared = Join-Path (Split-Path -Parent $scriptDir) "self-test.ps1"

if (-not (Test-Path -LiteralPath $shared -PathType Leaf)) {
    throw "Missing root self-test: $shared"
}

& $shared @args
