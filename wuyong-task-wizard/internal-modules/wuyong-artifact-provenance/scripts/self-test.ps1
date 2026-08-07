$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
py -3 (Join-Path $scriptDir "selftest.py")
exit $LASTEXITCODE
