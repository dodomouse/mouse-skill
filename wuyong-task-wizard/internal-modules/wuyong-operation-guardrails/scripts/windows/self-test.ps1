$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$skillName = Split-Path -Leaf $skillDir

foreach ($relative in @(
    "SKILL.md",
    "VERSION",
    "README.md",
    "references/README.md",
    "templates/README.md",
    "templates/guardrail-decision-template.md",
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

$searchText = $skill + "`n" + $readme
foreach ($dir in @("references", "templates", "scripts")) {
    Get-ChildItem -Path (Join-Path $skillDir $dir) -Recurse -File | ForEach-Object {
        $searchText += "`n" + (Get-Content -Raw -Encoding UTF8 $_.FullName)
    }
}
$guardrailPatterns = @("force push", "reset --hard", "git clean", "rm -rf", "allowed_paths", "no_touch_paths", "needs_user_decision", "sensitive material", "Markdown-only", "tmux send-keys", "interactive-session-control", "capture-pane")
foreach ($pattern in $guardrailPatterns) {
    if (-not $searchText.Contains($pattern)) { throw "Missing required pattern for ${skillName}: $pattern" }
}

Write-Host "$skillName self-test passed."
