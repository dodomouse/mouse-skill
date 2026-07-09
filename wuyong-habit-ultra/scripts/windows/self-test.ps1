$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Resolve-Path (Join-Path $scriptDir "..\..")
$repoDir = Resolve-Path (Join-Path $skillDir "..")

foreach ($relative in @("SKILL.md", "VERSION", "README.md", "config.yaml", "skill.capability.json")) {
  if (-not (Test-Path (Join-Path $skillDir $relative))) { throw "Missing $relative" }
}

$skill = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "SKILL.md")
$readme = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "README.md")
$config = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "config.yaml")

foreach ($needle in @("name: wuyong-habit-ultra", "canonical_skill: wuyong-habit", "forced_profile: ultra", "执行硬规则", "允许降级原因", "compatibility_entry: true", "Downshift Record")) {
  if (-not (($skill + "`n" + $readme + "`n" + $config).Contains($needle))) { throw "Missing $needle" }
}

$env:PYTHONPATH = Join-Path $repoDir "scripts"
python (Join-Path $repoDir "scripts\run_habit_profile_resolution_selftest.py") | Out-Null
python (Join-Path $repoDir "scripts\run_habit_ultra_gate_selftest.py") | Out-Null
python (Join-Path $repoDir "scripts\run_habit_agent_pool_continuity_selftest.py") | Out-Null

Write-Output "wuyong-habit-ultra compatibility self-test passed."
