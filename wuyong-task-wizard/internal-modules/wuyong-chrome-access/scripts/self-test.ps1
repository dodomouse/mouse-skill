$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$target = Join-Path (Join-Path $scriptDir "windows") "self-test.ps1"
if (-not (Test-Path -LiteralPath $target)) {
  throw "Missing Windows self-test script: $target"
}
& $target @args
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$pythonCommand = $null
$pythonPrefix = @()
foreach ($commandName in @("py", "python", "python3")) {
  $candidate = Get-Command $commandName -ErrorAction SilentlyContinue
  if (-not $candidate) { continue }
  $prefix = if ($commandName -eq "py") { @("-3") } else { @() }
  try {
    & $candidate.Source @prefix -c "import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) {
      $pythonCommand = $candidate.Source
      $pythonPrefix = $prefix
      break
    }
  } catch {
  }
}
if (-not $pythonCommand) {
  throw "Python 3 is required; tried py -3, python, and python3."
}
& $pythonCommand @pythonPrefix -X utf8 -B (Join-Path $scriptDir "chrome_conservative_gate_selftest.py")
exit $LASTEXITCODE
