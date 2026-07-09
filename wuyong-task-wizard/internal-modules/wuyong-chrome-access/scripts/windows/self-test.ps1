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

$scriptText = Get-Content -LiteralPath $script -Raw -Encoding UTF8
foreach ($needle in @(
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
  "export-observation-summary",
  "powershell_executable",
  "chrome_running_windows",
  "activate_chrome_windows",
  "open_url_windows",
  "execute_click_windows",
  "execute_type_windows",
  "execute_hotkey_windows",
  "execute_click_macos",
  "execute_type_macos",
  "execute_hotkey_macos",
  "scan_forbidden_credential_terms",
  "validate_artifact_root"
)) {
  if (-not $scriptText.Contains($needle)) {
    throw "chrome_access.py missing marker: $needle"
  }
}

Write-Host "PASS: wuyong-chrome-access Windows self-test markers"
