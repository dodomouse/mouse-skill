$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$skillName = Split-Path -Leaf $skillDir

foreach ($relative in @(
    "MODULE.md",
    "VERSION",
    "README.md",
    "module.capability.json",
    "references/README.md",
    "templates/vertical-slice-plan-template.md",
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
    if (-not (Test-Path (Join-Path $skillDir $relative))) {
        throw "Missing $relative"
    }
}

$version = (Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "VERSION")).Trim()
if (-not $version) { throw "VERSION is empty" }

$module = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "MODULE.md")
$readme = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "README.md")
$capability = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "module.capability.json") | ConvertFrom-Json
if ($capability.module.module_id -ne $skillName) { throw "module.module_id does not match module directory" }
$searchText = $module + "`n" + $readme
foreach ($dir in @("references", "templates")) {
    $path = Join-Path $skillDir $dir
    if (Test-Path $path) {
        Get-ChildItem -Path $path -Recurse -File | ForEach-Object {
            $searchText += "`n" + (Get-Content -Raw -Encoding UTF8 $_.FullName)
        }
    }
}

foreach ($pattern in @("vertical slice", "acceptance", "evidence", "rollback", "blocked_by", "demo_or_verify", "business_value", "integration_owner", "dependency_status", "expand", "contract")) {
    if (-not $searchText.Contains($pattern)) { throw "Missing required pattern for ${skillName}: $pattern" }
}

Write-Host "$skillName self-test passed."
