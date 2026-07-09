$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillDir = Split-Path -Parent $ScriptDir

function Invoke-Python3 {
  $pythonLauncher = Get-Command py -ErrorAction SilentlyContinue
  if ($pythonLauncher) {
    $pyCanRun = $false
    try {
      $null = & $pythonLauncher.Source -3 -c "import sys; raise SystemExit(0 if sys.version_info.major >= 3 else 1)" 2>&1
      $pyCanRun = ($LASTEXITCODE -eq 0)
    } catch {
      $pyCanRun = $false
    }
    if ($pyCanRun) {
      & $pythonLauncher.Source -3 @args
      if ($LASTEXITCODE -ne 0) { throw "Python command failed with exit code $LASTEXITCODE" }
      return
    }
  }

  $python = Get-Command python -ErrorAction SilentlyContinue
  if ($python) {
    & $python.Source -c "import sys; raise SystemExit(0 if sys.version_info.major >= 3 else 1)" | Out-Null
    if ($LASTEXITCODE -eq 0) {
      & $python.Source @args
      if ($LASTEXITCODE -ne 0) { throw "Python command failed with exit code $LASTEXITCODE" }
      return
    }
  }

  throw "Python 3 launcher not found; install Python or ensure py/python is on PATH"
}

$Required = @(
  "SKILL.md",
  "VERSION",
  "skill.capability.json",
  "templates/source-card-template.md",
  "templates/claim-map-template.md",
  "templates/adoption-matrix-template.md",
  "references/no-vendor-policy.md",
  "scripts/intake_external_reference.py"
)

foreach ($Path in $Required) {
  $Full = Join-Path $SkillDir $Path
  if (!(Test-Path $Full)) { throw "missing required file: $Path" }
}

Invoke-Python3 (Join-Path $SkillDir "scripts/intake_external_reference.py") (Join-Path $SkillDir "selftests/article-workflow-assets.fixture.md") | Out-String | Select-String "Source Card" | Out-Null
Write-Output "PASS wuyong-external-reference-intake self-test"
