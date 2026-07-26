$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Resolve-Path (Join-Path $scriptDir "..\..")
$repoDir = Resolve-Path (Join-Path $skillDir "..")

foreach ($relative in @("MODULE.md", "VERSION", "README.md", "config.yaml", "module.capability.json")) {
  if (-not (Test-Path (Join-Path $skillDir $relative))) { throw "Missing $relative" }
}

$skill = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "MODULE.md")
$config = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "config.yaml")

foreach ($needle in @("name: wuyong-habit-lite", "canonical_skill: wuyong-habit", "normalized_profile_hint: lite", "compatibility_entry: true", "single_agent_fallback")) {
  if (-not (($skill + "`n" + $config).Contains($needle))) { throw "Missing $needle" }
}

$env:PYTHONPATH = Join-Path $repoDir "scripts"
python (Join-Path $repoDir "scripts\run_habit_profile_resolution_selftest.py") | Out-Null

Write-Output "wuyong-habit-lite compatibility self-test passed."
