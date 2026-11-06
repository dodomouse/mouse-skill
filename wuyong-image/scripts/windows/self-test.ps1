$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path (Split-Path -Parent $scriptDir) "self-test.ps1") @args
exit $LASTEXITCODE
