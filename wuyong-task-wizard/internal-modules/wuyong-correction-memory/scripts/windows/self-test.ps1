$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$skillName = Split-Path -Leaf $skillDir
$repoRoot = Split-Path -Parent $skillDir

function Invoke-Python3 {
    $pythonLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pythonLauncher) {
        & $pythonLauncher.Source -3 @args
        if ($LASTEXITCODE -ne 0) { throw "Python command failed with exit code $LASTEXITCODE" }
        return
    }

    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python) {
        & $python.Source -c "import sys; raise SystemExit(0 if sys.version_info.major >= 3 else 1)" | Out-Null
        if ($LASTEXITCODE -eq 0) {
            & $python.Source @args
            if ($LASTEXITCODE -ne 0) { throw "Python command failed with exit code $LASTEXITCODE" }
            return
        }
    }

    throw "Python 3 launcher not found; install Python or ensure py/python is on PATH"
}

foreach ($relative in @(
    "SKILL.md",
    "VERSION",
    "README.md",
    "references/README.md",
    "templates/README.md",
    "references/benchmark-absorption.md",
    "references/correction-capture-policy.md",
    "references/recall-policy.md",
    "references/promotion-policy.md",
    "references/self-improving-memory.md",
    "references/correction-taxonomy.md",
    "templates/correction-entry-template.md",
    "templates/error-entry-template.md",
    "templates/feature-request-entry-template.md",
    "templates/reflection-entry-template.md",
    "templates/self-improving-index-template.md",
    "templates/avoidance-checklist-template.md",
    "templates/correction-promotion-proposal-template.md",
    "selftests/correction-memory-cases.md",
    "scripts/tool.py",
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
$benchmark = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "references\benchmark-absorption.md")
if ($skill -notmatch "(?m)^name:\s+$([regex]::Escape($skillName))\s*$") { throw "Missing matching frontmatter name" }
if ($skill -notmatch "(?m)^description:\s+.+$") { throw "Missing frontmatter description" }

foreach ($pattern in @("Capture", "Recall", "Avoid", "Promote", "Discard", "capture", "recall", "avoid", "promote", "discard")) {
    if (-not $skill.Contains($pattern)) { throw "SKILL.md missing $pattern" }
}

$selfImproving = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "references\self-improving-memory.md")
$readme = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "README.md")
$tool = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "scripts\tool.py")
foreach ($pattern in @("self-improving", "HOT", "WARM", "COLD", "errors.md", "feature-requests.md", "reflections.md", "Postflight Learning Summary")) {
    if (-not (($skill + $selfImproving + $readme).Contains($pattern))) { throw "self-improving docs missing $pattern" }
}
foreach ($pattern in @("log-correction", "log-error", "log-feature", "log-reflection", "preflight", "postflight", "sanitize_text")) {
    if (-not $tool.Contains($pattern)) { throw "tool.py missing $pattern" }
}

foreach ($pattern in @("self-improvement", "extract-learnings", "no-vendor", "Wuyong adaptation")) {
    if (-not $benchmark.Contains($pattern)) { throw "benchmark-absorption.md missing $pattern" }
}

$repoSelftest = Join-Path (Join-Path $repoRoot "scripts") "run_self_improving_selftest.py"
if (Test-Path -LiteralPath $repoSelftest) {
    Invoke-Python3 $repoSelftest | Out-Null
} else {
    Write-Host "Skipping repo-level self-improving selftest; repository scripts directory is not installed with the skill."
}

Write-Host "$skillName self-test passed."
