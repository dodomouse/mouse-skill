$ErrorActionPreference = "Stop"

$skillDir = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$selftest = Join-Path $skillDir "scripts/workflow_runtime_selftest.py"

& py -3 $selftest
if ($LASTEXITCODE -ne 0) {
    throw "wuyong-workflow-runtime deterministic self-test failed"
}

Write-Output "PASS: wuyong-workflow-runtime deterministic self-test"
