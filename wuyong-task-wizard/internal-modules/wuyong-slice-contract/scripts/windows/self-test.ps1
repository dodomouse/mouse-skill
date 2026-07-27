$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$skillName = Split-Path -Leaf $skillDir

foreach ($relative in @(
    "MODULE.md",
    "VERSION",
    "README.md",
    "module.capability.json",
    "templates/slice-contract-template.md",
    "references/complexity-budget.md",
    "scripts/install.sh",
    "scripts/install.ps1",
    "scripts/self-test.sh",
    "scripts/self-test.ps1",
    "scripts/macos/install.sh",
    "scripts/macos/self-test.sh",
    "scripts/linux/install.sh",
    "scripts/linux/self-test.sh",
    "scripts/windows/install.ps1",
    "scripts/windows/self-test.ps1"
)) {
    if (-not (Test-Path (Join-Path $skillDir $relative))) { throw "Missing $relative" }
}

$module = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "MODULE.md")
$readme = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "README.md")
$capability = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "module.capability.json") | ConvertFrom-Json
if ($capability.module.module_id -ne $skillName) { throw "module.module_id does not match module directory" }
foreach ($pattern in @("primary_goal", "primary_output", "allowed_reads", "allowed_writes", "allowed_files", "no_touch", "max_change_budget", "verification_command", "done_when", "stop_when", "pending", "running", "done", "partial", "blocked", "unverified", "out_of_scope", "blocked_by", "demo_or_verify", "business_value", "integration_owner", "dependency_status")) {
    if (-not (($module + "`n" + $readme + "`n" + (Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "templates/slice-contract-template.md")) + "`n" + (Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "references/complexity-budget.md"))).Contains($pattern))) {
        throw "Missing required pattern for ${skillName}: $pattern"
    }
}

Write-Host "$skillName self-test passed."
