$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$repoDir = Split-Path -Parent $skillDir

foreach ($path in @("MODULE.md", "VERSION", "README.md", "config.yaml", "references\mode-contract.md")) {
  if (-not (Test-Path (Join-Path $skillDir $path))) { throw "Missing $path" }
}

$env:PYTHONPATH = Join-Path $repoDir "scripts"
python (Join-Path $repoDir "scripts\run_habit_profile_resolution_selftest.py") | Out-Null
python (Join-Path $repoDir "scripts\run_habit_adaptive_concurrency_selftest.py") | Out-Null
Write-Host "wuyong-habit self-test passed."
