$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)

$required = @(
    "MODULE.md",
    "VERSION",
    "README.md",
    "references/README.md",
    "templates/README.md",
    "templates/frontend-business-semantics-report-template.md",
    "templates/control-semantics-table-template.md",
    "templates/manual-testcase-mapping-template.md",
    "templates/click-path-model-template.md"
)

foreach ($item in $required) {
    $path = Join-Path $skillDir $item
    if (-not (Test-Path $path)) {
        throw "missing required file: $path"
    }
}

$skill = Get-Content -Raw -LiteralPath (Join-Path $skillDir "MODULE.md")
if ($skill -notmatch "wuyong-frontend-business-map") { throw "missing skill name marker" }
$control = Get-Content -Raw -LiteralPath (Join-Path $skillDir "templates/control-semantics-table-template.md")
if ($control -notmatch "Control Semantics Table") { throw "missing control semantics marker" }
$click = Get-Content -Raw -LiteralPath (Join-Path $skillDir "templates/click-path-model-template.md")
if ($click -notmatch "Click Path Model") { throw "missing click path marker" }
Write-Host "wuyong-frontend-business-map self-test passed."
