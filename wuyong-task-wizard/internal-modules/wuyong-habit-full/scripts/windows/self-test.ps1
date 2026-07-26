$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Resolve-Path (Join-Path $scriptDir "..\..")
$repoDir = $skillDir.Path
while (-not (Test-Path (Join-Path $repoDir "wuyong-skill-versions.md"))) {
  $parent = Split-Path -Parent $repoDir
  if ([string]::IsNullOrWhiteSpace($parent) -or $parent -eq $repoDir) { throw "Repository root not found" }
  $repoDir = $parent
}

foreach ($relative in @("MODULE.md", "VERSION", "README.md", "config.yaml", "module.capability.json")) {
  if (-not (Test-Path (Join-Path $skillDir $relative))) { throw "Missing $relative" }
}

$skill = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "MODULE.md")
$config = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "config.yaml")

foreach ($needle in @("name: wuyong-habit-full", "canonical_skill: wuyong-habit", "normalized_profile_hint: full", "compatibility_entry: true", "single_agent_fallback", "started_at", "single_agent_is_not_real_parallel")) {
  if (-not (($skill + "`n" + $config).Contains($needle))) { throw "Missing $needle" }
}

$env:PYTHONPATH = Join-Path $repoDir "scripts"
python (Join-Path $repoDir "scripts\run_habit_profile_resolution_selftest.py") | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Habit profile resolution selftest failed: $LASTEXITCODE" }

Write-Output "wuyong-habit-full compatibility self-test passed."
