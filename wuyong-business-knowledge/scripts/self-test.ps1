$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$target = Join-Path $scriptDir "business_knowledge_selftest.py"

$python = Get-Command py -ErrorAction SilentlyContinue
$pythonPrefix = @("-3")
if (-not $python) {
    $python = Get-Command python -ErrorAction SilentlyContinue
    $pythonPrefix = @()
}
if (-not $python) {
    $python = Get-Command python3 -ErrorAction SilentlyContinue
    $pythonPrefix = @()
}
if (-not $python) {
    throw "Python 3 is required but 'py -3', 'python', and 'python3' are unavailable."
}

& $python.Source @pythonPrefix $target @args
if ($LASTEXITCODE -ne 0) {
    throw "Business Knowledge self-test failed with exit code $LASTEXITCODE"
}
