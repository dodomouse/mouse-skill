$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$skillName = Split-Path -Leaf $skillDir

function Invoke-Python3 {
    $pythonLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pythonLauncher) {
        $pyCanRun = $false
        try {
            $null = & $pythonLauncher.Source -3 -c "import sys; raise SystemExit(0 if sys.version_info.major >= 3 else 1)" 2>&1
            $pyCanRun = ($LASTEXITCODE -eq 0)
        } catch {
            $pyCanRun = $false
        }
        if ($pyCanRun) {
            & $pythonLauncher.Source -3 @args
            if ($LASTEXITCODE -ne 0) { throw "Python command failed with exit code $LASTEXITCODE" }
            return
        }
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
    "MODULE.md",
    "VERSION",
    "README.md",
    "module.capability.json",
    "agents/openai.yaml",
    "references/README.md",
    "references/senior-global-code-review.md",
    "scripts/install.sh",
    "scripts/install.ps1",
    "scripts/code_map_review_context.py",
    "scripts/codex_review.py",
    "scripts/task_scope_review.py",
    "scripts/self-test.sh",
    "scripts/self-test.ps1",
    "scripts/macos/install.sh",
    "scripts/macos/self-test.sh",
    "scripts/linux/install.sh",
    "scripts/linux/self-test.sh",
    "scripts/windows/install.ps1",
    "scripts/windows/self-test.ps1",
    "templates/task-scope-review.schema.json"
)) {
    if (-not (Test-Path (Join-Path $skillDir $relative))) { throw "Missing $relative" }
}

$version = (Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "VERSION")).Trim()
if (-not $version) { throw "VERSION is empty" }

$skill = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "MODULE.md")
$readme = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "README.md")
$reference = Get-Content -Raw -Encoding UTF8 (Join-Path (Join-Path $skillDir "references") "senior-global-code-review.md")
$helper = Get-Content -Raw -Encoding UTF8 (Join-Path (Join-Path $skillDir "scripts") "codex_review.py")
$codeMapHelper = Get-Content -Raw -Encoding UTF8 (Join-Path (Join-Path $skillDir "scripts") "code_map_review_context.py")
$taskScopeHelper = Get-Content -Raw -Encoding UTF8 (Join-Path (Join-Path $skillDir "scripts") "task_scope_review.py")
$taskScopeSchema = Get-Content -Raw -Encoding UTF8 (Join-Path (Join-Path $skillDir "templates") "task-scope-review.schema.json")
$searchText = $skill + "`n" + $readme + "`n" + $reference + "`n" + $helper + "`n" + $codeMapHelper + "`n" + $taskScopeHelper + "`n" + $taskScopeSchema

if ($skill -notmatch "(?m)^name:\s+$([regex]::Escape($skillName))\s*$") { throw "Missing matching frontmatter name" }
if ($skill -notmatch "(?m)^description:\s+.+$") { throw "Missing frontmatter description" }

foreach ($pattern in @(
    "Knowledge Preflight",
    "knowledgeUsageLedger",
    "knowledgeContributionProposals",
    "proposal-only",
    "CONFIRMED",
    "LIKELY_RISK",
    "INCONCLUSIVE",
    "NOT_APPLICABLE",
    "impactSurface",
    "evidenceChain",
    "stateWrites",
    "downstreamConsumers",
    "AISKILL_CODEX_REVIEW_YOLO",
    "accepted/actionable",
    "select_target",
    "Code Map Review Context",
    "code_map_status",
    "Task/Scope Compliance",
    "finding_type",
    "acceptance_missing",
    "acceptance_partial",
    "implementation_mismatch",
    "unrequested_behavior",
    "unrequested_refactor",
    "unrequested_dependency_change",
    "unrequested_build_or_config_change",
    "changed_file_without_acceptance_mapping",
    "out_of_scope_change"
)) {
    if (-not $searchText.Contains($pattern)) { throw "Missing required pattern for ${skillName}: $pattern" }
}

$capability = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "module.capability.json") | ConvertFrom-Json
$expectedRoutes = @("explicit-review", "high-risk-review", "publish")
$actualWizardBranches = @($capability.routing.wizard_branches | Sort-Object)
$actualMenuBranches = @($capability.scheduling.menu_branches | Sort-Object)
$sortedExpectedRoutes = @($expectedRoutes | Sort-Object)
if (Compare-Object $sortedExpectedRoutes $actualWizardBranches) {
    throw "routing.wizard_branches must be exactly explicit-review, high-risk-review, publish"
}
if (Compare-Object $sortedExpectedRoutes $actualMenuBranches) {
    throw "scheduling.menu_branches must be exactly explicit-review, high-risk-review, publish"
}
$whenToUse = @($capability.scheduling.when_to_use)
if ($whenToUse.Count -ne 3) {
    throw "scheduling.when_to_use must contain exactly 3 scoped entries"
}
$whenToUseText = $whenToUse -join "`n"
foreach ($marker in @("diff", "high-risk review", "publish")) {
    if (-not $whenToUseText.Contains($marker)) {
        throw "scheduling.when_to_use missing scoped marker: $marker"
    }
}

$repoRoot = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $skillDir))
Invoke-Python3 (Join-Path $repoRoot "scripts/run_codereview_selftest.py")
Invoke-Python3 (Join-Path $repoRoot "scripts/run_codereview_code_map_integration_selftest.py")
Invoke-Python3 (Join-Path $repoRoot "scripts/run_task_compliance_review_selftest.py")

Write-Host "$skillName self-test passed."
