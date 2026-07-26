$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$skillName = Split-Path -Leaf $skillDir

foreach ($relative in @(
    "MODULE.md",
    "VERSION",
    "README.md",
    "references/README.md",
    "references/sync-matrix.md",
    "references/agent-memory-policy.md",
    "references/closeout-routing.md",
    "templates/README.md",
    "templates/closeout-sync-report-template.md",
    "templates/docs-sync-proposal-template.md",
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

$skill = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "MODULE.md")
$readme = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "README.md")
if ($skill -notmatch "(?m)^name:\s+$([regex]::Escape($skillName))\s*$") { throw "Missing matching frontmatter name" }
if ($skill -notmatch "(?m)^description:\s+.+$") { throw "Missing frontmatter description" }
foreach ($pattern in @("核心约束", "标准流程")) {
    if (-not $skill.Contains($pattern)) { throw "MODULE.md missing $pattern" }
}
foreach ($pattern in @("## 适用场景", "## 自检")) {
    if (-not $readme.Contains($pattern)) { throw "README.md missing $pattern" }
}

$searchText = $skill + "`n" + $readme
foreach ($dir in @("references", "templates")) {
    Get-ChildItem -Path (Join-Path $skillDir $dir) -Recurse -File | ForEach-Object {
        $searchText += "`n" + (Get-Content -Raw -Encoding UTF8 $_.FullName)
    }
}

foreach ($pattern in @(
    "closeout",
    "README",
    "AGENTS.md",
    "docs",
    "CONTEXT_ROOT",
    "ARTIFACT_ROOT",
    "KNOWLEDGE_ROOT",
    "proposal",
    "raw evidence",
    "updated",
    "unchanged",
    "needs-review",
    "blocked",
    "普通 Direct Execution 不加载",
    "不是公开入口",
    "不新增主菜单项",
    "Closeout Sync Report",
    "Docs Sync Proposal"
)) {
    if (-not $searchText.Contains($pattern)) { throw "Missing required pattern for ${skillName}: $pattern" }
}

$installPs1 = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "scripts/windows/install.ps1")
foreach ($pattern in @(
    'INTERNAL_MODULE_INSTALL_BLOCKED',
    'exit 2'
)) {
    if (-not $installPs1.Contains($pattern)) { throw "install.ps1 missing internal module guard: $pattern" }
}
if (-not $readme.Contains('powershell -ExecutionPolicy Bypass -File')) { throw "README.md missing Windows 11 PowerShell command" }
if (-not $readme.Contains('py -3 scripts\run_closeout_sync_selftest.py')) { throw "README.md missing Windows 11 Python command" }

Write-Host "$skillName self-test passed."
