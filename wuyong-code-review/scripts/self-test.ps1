$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$target = Join-Path (Split-Path -Parent $scriptDir) "selftests/code_review_selftest.py"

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
    throw "Python 3 is required for code-review validation."
}

& $python.Source @pythonPrefix -X utf8 -B $target @args
exit $LASTEXITCODE
