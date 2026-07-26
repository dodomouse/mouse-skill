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

$required = @(
  "SKILL.md",
  "VERSION",
  "references\routing-matrix.md",
  "references\internal-skill-coverage.md",
  "references\legacy-input-normalization.md",
  "templates\task-wizard-output-template.md",
  "scripts\parse_task_wizard_activation.py"
)
foreach ($relative in $required) {
  if (-not (Test-Path -LiteralPath (Join-Path $skillDir $relative))) {
    throw "Missing $relative"
  }
}

$skill = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "SKILL.md")
$routing = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "references\routing-matrix.md")
$coverage = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "references\internal-skill-coverage.md")
$legacyContract = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "references\legacy-input-normalization.md")
$template = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "templates\task-wizard-output-template.md")
$combined = $skill + "`n" + $routing + "`n" + $coverage

$lineCount = ($skill -split "`r?`n").Count
if ($lineCount -gt 300) {
  throw "SKILL.md exceeds 300 lines: $lineCount"
}

foreach ($marker in @(
  "minimum_model_class: strong-agentic-coding-model",
  "gpt-5.6-sol",
  "weak_model_compatibility: best-effort",
  "Direct Execution",
  "Managed Workflow",
  "Verification Gate",
  "startup_references_loaded: 0",
  "default_runtime_artifacts: none",
  "default_user_confirmations: 0"
)) {
  if (-not $combined.Contains($marker)) {
    throw "Missing strong-model marker: $marker"
  }
}

foreach ($marker in @(
  "wuyong-bugfix-discipline",
  "wuyong-diagnose-loop",
  "wuyong-tdd-slice",
  "wuyong-change-impact-reviewer",
  "wuyong-verification-orchestrator",
  "wuyong-external-capability-adapter",
  "wuyong-optimize-test",
  "Full Load Gate"
)) {
  if ($combined.Contains($marker)) {
    throw "Removed marker remains: $marker"
  }
}

$parserPath = Join-Path $skillDir "scripts\parse_task_wizard_activation.py"
$launcher = Get-Command py -ErrorAction SilentlyContinue
$previousPythonIoEncoding = $env:PYTHONIOENCODING
try {
  $env:PYTHONIOENCODING = "gbk"
  $encodingProbe = [string][char]0xFFFD
  if ($launcher) {
    & $launcher.Source -3 $parserPath $encodingProbe | Out-Null
  } else {
    $python = Get-Command python -ErrorAction Stop
    & $python.Source $parserPath $encodingProbe | Out-Null
  }
  if ($LASTEXITCODE -ne 0) { throw "Activation parser failed under a GBK stdout locale" }
} finally {
  if ($null -eq $previousPythonIoEncoding) {
    Remove-Item Env:PYTHONIOENCODING -ErrorAction SilentlyContinue
  } else {
    $env:PYTHONIOENCODING = $previousPythonIoEncoding
  }
}
if ($launcher) {
  $legacyJson = & $launcher.Source -3 $parserPath "use Superpowers to complete task"
} else {
  $python = Get-Command python -ErrorAction Stop
  $legacyJson = & $python.Source $parserPath "use Superpowers to complete task"
}
if ($LASTEXITCODE -ne 0) { throw "Activation parser failed" }
$legacy = $legacyJson | ConvertFrom-Json
if ($legacy.legacy_request -ne "superpowers") { throw "Legacy request was not normalized" }
if ($legacy.normalized_to -ne "wizard-strict-execution") { throw "Legacy target mismatch" }
if ($legacy.external_provider_called -ne $false) { throw "Legacy request called an external provider" }
if ([string]::IsNullOrWhiteSpace($legacy.legacy_notice)) { throw "Legacy notice missing" }
if (-not $legacy.legacy_notice.Contains("Wizard")) { throw "Legacy notice must name Wizard" }

if ($launcher) {
  $supervisorJson = & $launcher.Source -3 $parserPath '$wuyong-task-wizard -s 修复问题'
} else {
  $supervisorJson = & $python.Source $parserPath '$wuyong-task-wizard -s 修复问题'
}
if ($LASTEXITCODE -ne 0) { throw "Supervisor compatibility parsing failed" }
$supervisor = $supervisorJson | ConvertFrom-Json
if ($supervisor.supervisor_requested -ne $true) { throw "-s was not recognized as compatibility input" }
if ($supervisor.activation_flag -ne "-s") { throw "-s compatibility activation flag mismatch" }
if ($supervisor.external_provider_called -ne $false) { throw "-s compatibility called an external provider" }

foreach ($marker in @(
  "supervisor_compatibility_status: blocked-control-plane-removed",
  "worker_mode_required: false",
  "worker_cohort_required: false",
  "solo_execution_allowed: true"
)) {
  if (-not $legacyContract.Contains($marker)) {
    throw "Missing removed Supervisor contract marker: $marker"
  }
}

if (-not $legacyContract.Contains("Direct Execution")) {
  throw "Missing Direct Execution fallback marker"
}

if (-not $template.Contains("Verification Gate")) {
  throw "Missing Verification Gate output marker"
}

Write-Output "wuyong-task-wizard self-test passed."
