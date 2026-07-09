$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$skillName = Split-Path -Leaf $skillDir

foreach ($relative in @(
    "SKILL.md",
    "VERSION",
    "README.md",
    "references/README.md",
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

$skill = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "SKILL.md")
$readme = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "README.md")
if ($skill -notmatch "(?m)^name:\s+$([regex]::Escape($skillName))\s*$") { throw "Missing matching frontmatter name" }
if ($skill -notmatch "(?m)^description:\s+.+$") { throw "Missing frontmatter description" }
foreach ($pattern in @("核心约束", "标准流程")) {
    if (-not $skill.Contains($pattern)) { throw "SKILL.md missing $pattern" }
}
foreach ($pattern in @("## 适用场景", "## 自检")) {
    if (-not $readme.Contains($pattern)) { throw "README.md missing $pattern" }
}

$patternsBySkill = @{
    "wuyong-skill-auditor" = @("CUSTOM_SKILL_SPEC.md", "wuyong-skill-versions.md", "no-vendor", "pass", "partial", "blocked", "unverified")
    "wuyong-hmex-intake" = @("Human", "Machine", "Evidence", "eXception", "work order", "exit contract")
    "wuyong-knowledge-router" = @("CONTEXT_ROOT", "ARTIFACT_ROOT", "KNOWLEDGE_ROOT", "sensitive material", "knowledge-update-proposal")
    "wuyong-code-map" = @("只读", "code map", "entrypoints", "boundaries", "no-touch")
    "wuyong-testcase-normalizer" = @("normalized testcase", "traceability", "gap report", "executable", "needs_clarification")
    "wuyong-interface-designer" = @("contract", "interface", "options", "selected design", "ADR")
    "wuyong-vertical-slice-planner" = @("vertical slice", "task graph", "acceptance", "evidence", "rollback")
    "wuyong-evidence-guardian" = @("ARTIFACT_ROOT", "CONTEXT_ROOT", "evidence manifest", "raw evidence", "pass", "partial", "blocked", "unverified", "browser-session-artifacts", "HAR", "tmux scrollback")
}

if (-not $patternsBySkill.ContainsKey($skillName)) { throw "Unsupported support skill: $skillName" }
$searchText = $skill + "`n" + $readme
foreach ($dir in @("references", "templates")) {
    $path = Join-Path $skillDir $dir
    if (Test-Path $path) {
        Get-ChildItem -Path $path -Recurse -File | ForEach-Object {
            $searchText += "`n" + (Get-Content -Raw -Encoding UTF8 $_.FullName)
        }
    }
}

foreach ($pattern in $patternsBySkill[$skillName]) {
    if (-not $searchText.Contains($pattern)) { throw "Missing required pattern for ${skillName}: $pattern" }
}

Write-Host "$skillName self-test passed."
