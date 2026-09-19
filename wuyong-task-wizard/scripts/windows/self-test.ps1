$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Resolve-Path (Join-Path $scriptDir "..\..")

function Invoke-Python3 {
  $launcher = Get-Command py -ErrorAction SilentlyContinue
  if ($launcher) {
    & $launcher.Source -3 @args
  } else {
    $python = Get-Command python -ErrorAction Stop
    & $python.Source @args
  }
  if ($LASTEXITCODE -ne 0) {
    throw "Python command failed with exit code $LASTEXITCODE"
  }
}

foreach ($relative in @(
  "SKILL.md",
  "VERSION",
  "references\natural-prose.md",
  "internal-runtime\natural-prose\natural_prose.py",
  "internal-runtime\natural-prose\naturalness_rules.py",
  "internal-runtime\natural-prose\selftest.py",
  "internal-runtime\agent-context\agent_context.py",
  "internal-runtime\agent-context\agent-context-pack-v1.schema.json",
  "internal-runtime\agent-context\selftest.py",
  "internal-runtime\session-store\wizard_session_store.py",
  "internal-runtime\session-store\selftest.py.source",
  "internal-modules\legacy-invocation-map.json",
  "scripts\wuyong_route_engine.py",
  "scripts\parse_task_wizard_activation.py"
)) {
  if (-not (Test-Path -LiteralPath (Join-Path $skillDir $relative))) {
    throw "Missing $relative"
  }
}

Invoke-Python3 (Join-Path $skillDir "internal-runtime\agent-context\selftest.py") | Out-Null
Invoke-Python3 (Join-Path $skillDir "internal-runtime\natural-prose\selftest.py") | Out-Null
Invoke-Python3 (Join-Path $skillDir "internal-runtime\session-store\selftest.py.source") | Out-Null

$wizard = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "SKILL.md")
foreach ($marker in @(
  "Instruction Analysis",
  "Risk Classification",
  "Authorization Boundary",
  "Optional Runtime Admission",
  "Verification Gate",
  "Final Reporting",
  "default_execution: direct",
  "managed_runtime_only_when_needed: true",
  "runtime_modules_loaded: 0",
  "runtime_artifacts_created: wizard-session-pair",
  "wizard_session_retention: 3",
  "task_context_loaded: false",
  "workflow_loaded: false",
  "startup_references_loaded: 0"
)) {
  if (-not $wizard.Contains($marker)) { throw "Missing Wizard marker: $marker" }
}

$aliasPath = Join-Path $skillDir "internal-modules\legacy-invocation-map.json"
$aliases = (Get-Content -Raw -Encoding UTF8 $aliasPath | ConvertFrom-Json).legacy_aliases
$parserPath = Join-Path $skillDir "scripts\parse_task_wizard_activation.py"
foreach ($name in @("wuyong-habit-ultra", "wuyong-habit-full", "wuyong-habit-lite", "wuyong-loop-task")) {
  $record = $aliases.$name
  if ($null -eq $record) { throw "Missing legacy alias: $name" }
  if (@($record.load_components).Count -ne 0) { throw "Legacy alias loads components: $name" }
  if ($record.create_runtime_artifact -ne $false) { throw "Legacy alias creates artifact: $name" }
  if ($record.user_confirmation -ne $false) { throw "Legacy alias requires confirmation: $name" }
  $result = (Invoke-Python3 $parserPath "`$$name fix issue") | ConvertFrom-Json
  if (-not (@($result.legacy_aliases) -contains $name)) { throw "Alias was not normalized: $name" }
  if ($result.runtime_artifact_created -ne $false) { throw "Normalization created artifact: $name" }
  foreach ($item in @($result.normalization_records)) {
    if (@($item.loaded_components).Count -ne 0) { throw "Normalization loaded retired component: $name" }
  }
}

$direct = (Invoke-Python3 $parserPath '$wuyong-task-wizard fix one file') | ConvertFrom-Json
if (@($direct.requested_modifiers).Count -ne 0) { throw "Direct route selected a modifier" }
if ($direct.runtime_artifact_created -ne $false) { throw "Direct route created an artifact" }
$loop = (Invoke-Python3 $parserPath '$wuyong-loop-task fix issue') | ConvertFrom-Json
if (-not (@($loop.requested_modifiers) -contains "bounded-recovery")) { throw "Loop alias did not select bounded recovery" }
if ($loop.runtime -ne "wuyong-workflow-runtime") { throw "Loop alias did not select Workflow Runtime" }

Write-Output "wuyong-task-wizard self-test passed."
