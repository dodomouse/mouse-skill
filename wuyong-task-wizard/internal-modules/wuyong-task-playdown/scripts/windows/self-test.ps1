$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Resolve-Path (Join-Path $scriptDir "..\..")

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

Invoke-Python3 -m py_compile (Join-Path $skillDir "scripts\tool.py")

foreach ($relative in @("VERSION", "references\schema.md")) {
  if (-not (Test-Path (Join-Path $skillDir $relative))) { throw "Missing $relative" }
}

if ((-not (Test-Path (Join-Path $skillDir "MODULE.md"))) -and (-not (Test-Path (Join-Path $skillDir "SKILL.md")))) {
  throw "Missing MODULE.md or SKILL.md"
}

$contractDoc = Join-Path $skillDir "MODULE.md"
if (-not (Test-Path $contractDoc)) { $contractDoc = Join-Path $skillDir "SKILL.md" }
$text = (Get-Content -Raw -Encoding UTF8 $contractDoc) + "`n" + (Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "references\schema.md"))
foreach ($needle in @("sequential only", "one active slice at a time", "auto-readonly", "auto-within-contract", "full-auto-playdown", "code-map", "interface-design", "vertical-slice", "test-complement", "closeout-proposal", "profile=ultra", "delegation decision", "no automatic commit", "no automatic push", "no automatic knowledge write", "allowed_files", "verification_command", "failed", "blocked", "unverified", "out_of_scope")) {
  if (-not $text.Contains($needle)) { throw "Missing $needle" }
}

Write-Output "wuyong-task-playdown self-test passed."
