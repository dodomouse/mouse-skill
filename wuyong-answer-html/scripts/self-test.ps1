$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$target = Join-Path $scriptDir "selftest.py"

$python = Get-Command py -ErrorAction SilentlyContinue
$pythonPrefix = @("-3")
if (-not $python) {
    $python = Get-Command python3 -ErrorAction SilentlyContinue
    $pythonPrefix = @()
}
if (-not $python) {
    $python = Get-Command python -ErrorAction SilentlyContinue
    $pythonPrefix = @()
}
if (-not $python) {
    throw "Python 3 is required for Answer HTML validation."
}

& $python.Source @pythonPrefix -X utf8 -B $target @args
exit $LASTEXITCODE
