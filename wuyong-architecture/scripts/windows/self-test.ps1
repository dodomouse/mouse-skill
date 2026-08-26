$ErrorActionPreference = "Stop"
$skillDir = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path))
$selftest = Join-Path $skillDir "selftests/platform_validation_selftest.py.source"

function Resolve-Python3Command {
  $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
  if ($pyLauncher) {
    & $pyLauncher.Source -3 -X utf8 -B -c "import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) {
      return [PSCustomObject]@{ Path = $pyLauncher.Source; Prefix = @("-3") }
    }
  }

  foreach ($commandName in @("python3", "python")) {
    $candidate = Get-Command $commandName -ErrorAction SilentlyContinue
    if (-not $candidate) { continue }
    & $candidate.Source -X utf8 -B -c "import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) {
      return [PSCustomObject]@{ Path = $candidate.Source; Prefix = @() }
    }
  }

  throw "Python 3 is required for Architecture validation. Tried: py -3, python3, python."
}

$python = Resolve-Python3Command
& $python.Path @($python.Prefix) -X utf8 -B $selftest --expected-platform windows
exit $LASTEXITCODE
