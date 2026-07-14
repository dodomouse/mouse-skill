$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$script = Join-Path (Join-Path $skillDir "scripts") "chrome_access.py"
$skill = Join-Path $skillDir "MODULE.md"
$capability = Join-Path $skillDir "module.capability.json"

function Require-File($Path) {
  if (-not (Test-Path -LiteralPath $Path)) {
    throw "missing $Path"
  }
}

function Invoke-Python3 {
  $pythonLauncher = Get-Command py -ErrorAction SilentlyContinue
  if ($pythonLauncher) {
    $output = & $pythonLauncher.Source -3 @args
    if ($LASTEXITCODE -ne 0) { throw "Python command failed with exit code $LASTEXITCODE" }
    return $output
  }

  $python = Get-Command python -ErrorAction SilentlyContinue
  if ($python) {
    $output = & $python.Source @args
    if ($LASTEXITCODE -ne 0) { throw "Python command failed with exit code $LASTEXITCODE" }
    return $output
  }

  throw "Python 3 launcher not found; install Python or ensure py/python is on PATH"
}

Require-File $script
Require-File $skill
Require-File $capability
Require-File (Join-Path (Join-Path $skillDir "templates") "chrome-access-request.schema.json")
Require-File (Join-Path (Join-Path $skillDir "templates") "chrome-download-manifest.schema.json")
Require-File (Join-Path (Join-Path $skillDir "references") "credential-sensitive-read-policy.md")

$skillText = Get-Content -LiteralPath $skill -Raw -Encoding UTF8
foreach ($needle in @(
  "foreground-readonly",
  "raw_credential_export_blocked",
  "download_policy_required",
  "readonly-worker",
  "public menu item"
)) {
  if (-not $skillText.Contains($needle)) {
    throw "MODULE.md missing marker: $needle"
  }
}

$helpText = Invoke-Python3 $script "--help" | Out-String
foreach ($command in @(
  "validate-request",
  "open-url-foreground",
  "observe-foreground-page",
  "capture-visible-text",
  "inspect-credentials-redacted",
  "download-file",
  "finalize-download",
  "adapter-capabilities",
  "run-action-plan",
  "start-readonly-worker",
  "export-observation-summary"
)) {
  if (-not $helpText.Contains($command)) {
    throw "chrome_access.py help missing command: $command"
  }
}

$readonlyRequest = Join-Path (Join-Path $skillDir "selftests") "sample-readonly-request.json"
$validationText = Invoke-Python3 $script "validate-request" "--request" $readonlyRequest "--format" "json" | Out-String
$validation = $validationText | ConvertFrom-Json
if ($validation.status -ne "chrome_access_request_valid") {
  throw "validate-request did not accept the readonly fixture"
}
if ($validation.credential_values_exported -ne $false) {
  throw "validate-request reported credential value export"
}

$capabilityText = Invoke-Python3 $script "adapter-capabilities" "--format" "json" | Out-String
$adapter = $capabilityText | ConvertFrom-Json
if ($adapter.status -ne "adapter_capabilities_reported") {
  throw "adapter-capabilities did not return the expected status"
}
if ($adapter.browser_control_plane -ne $false -or $adapter.public_http_server -ne $false) {
  throw "adapter-capabilities exposed a forbidden browser control plane"
}
if ($adapter.credential_values_exported -ne $false -or $adapter.raw_evidence_policy -ne "artifact-root-only") {
  throw "adapter-capabilities violated credential or raw evidence policy"
}

Write-Host "PASS: wuyong-chrome-access Windows behavioral self-test"
