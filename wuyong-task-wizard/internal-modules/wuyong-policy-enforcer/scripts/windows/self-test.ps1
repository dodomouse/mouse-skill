$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$moduleDir = Split-Path -Parent (Split-Path -Parent $scriptDir)

foreach ($relative in @(
    "MODULE.md",
    "README.md",
    "VERSION",
    "module.capability.json",
    "scripts/policy_engine.py",
    "scripts/policy_path_security.py",
    "scripts/policy_selftest.py",
    "scripts/tool.py",
    "templates/policy-request.schema.json",
    "templates/policy-decision.schema.json"
)) {
    if (-not (Test-Path (Join-Path $moduleDir $relative))) { throw "Missing $relative" }
}

& py -3 (Join-Path $moduleDir "scripts/policy_selftest.py")
if ($LASTEXITCODE -ne 0) { throw "Policy Enforcer deterministic selftest failed" }
Write-Host "wuyong-policy-enforcer windows self-test passed."
