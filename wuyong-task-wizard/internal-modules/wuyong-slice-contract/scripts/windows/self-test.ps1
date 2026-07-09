$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$skillName = Split-Path -Leaf $skillDir

foreach ($relative in @(
    "SKILL.md",
    "VERSION",
    "README.md",
    "skill.capability.json",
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

$skill = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "SKILL.md")
$readme = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "README.md")
if ($skill -notmatch "(?m)^name:\s+$([regex]::Escape($skillName))\s*$") { throw "Missing matching frontmatter name" }
foreach ($pattern in @("primary_goal", "primary_output", "allowed_reads", "allowed_writes", "allowed_files", "no_touch", "max_change_budget", "verification_command", "done_when", "stop_when", "pending", "running", "done", "partial", "blocked", "unverified", "out_of_scope")) {
    if (-not (($skill + "`n" + $readme + "`n" + (Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "templates/slice-contract-template.md")) + "`n" + (Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "references/complexity-budget.md"))).Contains($pattern))) {
        throw "Missing required pattern for ${skillName}: $pattern"
    }
}

Write-Host "$skillName self-test passed."
