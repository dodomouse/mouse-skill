$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Resolve-Path (Join-Path $scriptDir "..\..")

foreach ($relative in @("SKILL.md", "VERSION", "README.md", "config.yaml", "skill.capability.json")) {
  if (-not (Test-Path (Join-Path $skillDir $relative))) { throw "Missing $relative" }
}

$skill = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "SKILL.md")
$config = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "config.yaml")
$contract = $skill + "`n" + $config

foreach ($needle in @(
  "name: wuyong-habit-ultra",
  "canonical_skill: wuyong-habit",
  "forced_profile: ultra",
  "compatibility_entry: true",
  "parallel_only_for_independent_work_units: true",
  "owned_path_conflicts_serialize: true",
  "assignment_id",
  "runtime_agent_id_or_spawn_call_id",
  "single_agent_fallback",
  "real_parallel_required: true"
)) {
  if (-not $contract.Contains($needle)) { throw "Missing current strong-model contract marker: $needle" }
}

$forbiddenPatterns = @(
  '(?im)^\s*agent_floor\s*:',
  '(?im)^\s*(?:baseline|declared|desired|effective)_target_agent(?:_count|s)?\s*:',
  '(?i)full[_ -]?load',
  '(?i)continuous[_ -]?refill',
  '(?i)(?<![0-9])8\s*(?:agent|subagent|个)',
  '强制补位',
  '持续补位'
)
foreach ($pattern in $forbiddenPatterns) {
  if ($contract -match $pattern) { throw "Legacy fixed-concurrency contract remains: $pattern" }
}

Write-Output "wuyong-habit-ultra compatibility self-test passed."
