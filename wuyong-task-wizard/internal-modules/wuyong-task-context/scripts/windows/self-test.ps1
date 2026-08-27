$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$moduleDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$repoRoot = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $moduleDir))

foreach ($relative in @(
    "MODULE.md",
    "VERSION",
    "module.capability.json",
    "scripts/tool.py",
    "scripts/project_context_snapshot.py",
    "scripts/windows_snapshot_storage.py",
    "scripts/secure_control_file.py",
    "scripts/resume_load_plan.py",
    "templates/resume-load-plan.schema.json"
)) {
    if (-not (Test-Path -LiteralPath (Join-Path $moduleDir $relative) -PathType Leaf)) {
        throw "missing task-context asset: $relative"
    }
}

$install = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $moduleDir "scripts/install.ps1")
if (-not $install.Contains("INTERNAL_MODULE_INSTALL_BLOCKED")) {
    throw "internal module installer must remain blocked"
}

$python = Get-Command py -ErrorAction SilentlyContinue
$prefix = @("-3")
if (-not $python) {
    $python = Get-Command python -ErrorAction SilentlyContinue
    $prefix = @()
}
if (-not $python) { throw "Python is required" }

& $python.Source @prefix (Join-Path $moduleDir "scripts/resume_load_plan_selftest.py")
if ($LASTEXITCODE -ne 0) { throw "resume load plan selftest failed" }
$sourceOutput = (& $python.Source @prefix (Join-Path $repoRoot "scripts/run_task_context_selftest.py.source") | Out-String).TrimEnd()
if ($LASTEXITCODE -ne 0) { throw "task context selftest failed" }
$compatibilityOutput = (& $python.Source @prefix (Join-Path $repoRoot "scripts/run_task_context_selftest.py") | Out-String).TrimEnd()
if ($LASTEXITCODE -ne 0) { throw "task context compatibility selftest failed" }
if ($sourceOutput -ne $compatibilityOutput) { throw "task context selftest entry outputs diverged" }
Write-Host $sourceOutput

Write-Host "pass"
