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
    if ($LASTEXITCODE -ne 0) { throw "Python command failed with exit code ${LASTEXITCODE}: $($args -join ' ') :: $($output -join ' ')" }
    return $output
  }

  $python = Get-Command python -ErrorAction SilentlyContinue
  if ($python) {
    $output = & $python.Source @args
    if ($LASTEXITCODE -ne 0) { throw "Python command failed with exit code ${LASTEXITCODE}: $($args -join ' ') :: $($output -join ' ')" }
    return $output
  }

  throw "Python 3 launcher not found; install Python or ensure py/python is on PATH"
}

function Invoke-Python3AllowFailure {
  $pythonLauncher = Get-Command py -ErrorAction SilentlyContinue
  if ($pythonLauncher) { return (& $pythonLauncher.Source -3 @args) }
  $python = Get-Command python -ErrorAction SilentlyContinue
  if ($python) { return (& $python.Source @args) }
  throw "Python 3 launcher not found; install Python or ensure py/python is on PATH"
}

Require-File $script
Require-File "$script.source"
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

$sourceHash = (Get-FileHash -Algorithm SHA256 -LiteralPath "$script.source").Hash
$runtimeHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $script).Hash
if ($sourceHash -ne $runtimeHash) {
  throw "chrome_access.py does not match its protected source mirror"
}

$tempRoot = Join-Path ([IO.Path]::GetTempPath()) ("chrome-access-autonomy-" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $tempRoot | Out-Null
try {
  $request = Get-Content -LiteralPath $readonlyRequest -Raw -Encoding UTF8 | ConvertFrom-Json
  $request.allowed_actions = @("navigate", "click", "right-click", "type", "hotkey")
  $requestPath = Join-Path $tempRoot "ordinary-input.json"
  [IO.File]::WriteAllText($requestPath, ($request | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding($false)))
  $ordinary = (Invoke-Python3 $script "validate-request" "--request" $requestPath "--format" "json" | Out-String) | ConvertFrom-Json
  if ($ordinary.status -ne "chrome_access_request_valid") {
    throw "ordinary browser input was not accepted: $($ordinary.status)"
  }

  foreach ($semanticAction in @("form-submit", "upload", "send-message", "delete")) {
    $request.allowed_actions = @($semanticAction)
    $semanticPath = Join-Path $tempRoot ("semantic-" + $semanticAction + ".json")
    [IO.File]::WriteAllText($semanticPath, ($request | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding($false)))
    $semantic = (Invoke-Python3AllowFailure $script "validate-request" "--request" $semanticPath "--format" "json" | Out-String) | ConvertFrom-Json
    if ($semantic.status -ne "sensitive_action_blocked" -or -not $semantic.blocked_reason.Contains("compiled to supported click/type/hotkey primitives")) {
      throw "semantic action was not narrowed to implemented primitives: $semanticAction / $($semantic.status)"
    }
    if ($semantic.blocked_reason.Contains("confirmation")) {
      throw "semantic action narrowing emitted retired interaction vocabulary: $semanticAction"
    }
  }

  foreach ($trueRiskAction in @("purchase", "payment")) {
    $request.allowed_actions = @($trueRiskAction)
    $riskPath = Join-Path $tempRoot ("true-risk-" + $trueRiskAction + ".json")
    [IO.File]::WriteAllText($riskPath, ($request | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding($false)))
    $riskResult = (Invoke-Python3AllowFailure $script "validate-request" "--request" $riskPath "--format" "json" | Out-String) | ConvertFrom-Json
    if ($riskResult.status -ne "sensitive_action_blocked" -or -not $riskResult.blocked_reason.Contains("canonical Policy")) {
      throw "true-risk browser action bypassed canonical Policy: $trueRiskAction"
    }
  }

  $request.allow_download = $true
  $request.allowed_actions = @("download-file")
  $request.allowed_url_prefixes = @()
  $request.explicit_download_urls = @("https://example.invalid/release.zip", "https://example.invalid/tool.jar", "https://example.invalid/app.js")
  $downloadPath = Join-Path $tempRoot "download.json"
  [IO.File]::WriteAllText($downloadPath, ($request | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding($false)))
  $download = (Invoke-Python3 $script "validate-request" "--request" $downloadPath "--format" "json" | Out-String) | ConvertFrom-Json
  if ($download.status -ne "chrome_access_request_valid") {
    throw "download extension was incorrectly treated as execution risk: $($download.status)"
  }

  $request.requested_url = "https://example.invalid/OpenTest/product"
  $blockedPath = Join-Path $tempRoot "opentest.json"
  [IO.File]::WriteAllText($blockedPath, ($request | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding($false)))
  $blocked = (Invoke-Python3AllowFailure $script "validate-request" "--request" $blockedPath "--format" "json" | Out-String) | ConvertFrom-Json
  if ($blocked.status -ne "browser_product_launch_blocked") {
    throw "OpenTest browser launch boundary was not retained"
  }
} finally {
  Remove-Item -LiteralPath $tempRoot -Recurse -Force -ErrorAction SilentlyContinue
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
