$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$repoDir = $skillDir
while (-not (Test-Path (Join-Path $repoDir "wuyong-skill-versions.md"))) {
  $parent = Split-Path -Parent $repoDir
  if ([string]::IsNullOrWhiteSpace($parent) -or $parent -eq $repoDir) { throw "Repository root not found" }
  $repoDir = $parent
}

foreach ($path in @("MODULE.md", "VERSION", "README.md", "config.yaml", "references\mode-contract.md")) {
  if (-not (Test-Path (Join-Path $skillDir $path))) { throw "Missing $path" }
}

$contract = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "references\concurrency-contract.md")
foreach ($needle in @("minimum_assignment_count: 2", "minimum_runtime_identity_count: 2", "execution_time_overlap: true", "single_agent_is_not_real_parallel: true")) {
  if (-not $contract.Contains($needle)) { throw "Missing real-parallel contract marker: $needle" }
}

$env:PYTHONPATH = Join-Path $repoDir "scripts"
python (Join-Path $repoDir "scripts\run_habit_profile_resolution_selftest.py") | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Habit profile resolution selftest failed: $LASTEXITCODE" }
Write-Host "wuyong-habit self-test passed."
