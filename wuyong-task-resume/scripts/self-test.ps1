$ErrorActionPreference = "Stop"

function Invoke-Python3 {
  param(
    [Parameter(Mandatory = $true)]
    [string[]]$PythonArgs
  )
  $candidates = @(
    @("py", "-3"),
    @("python3"),
    @("python")
  )
  foreach ($candidate in $candidates) {
    $exe = $candidate[0]
    $prefixArgs = @()
    if ($candidate.Count -gt 1) {
      $prefixArgs = $candidate[1..($candidate.Count - 1)]
    }
    if ($null -eq (Get-Command $exe -ErrorAction SilentlyContinue)) {
      continue
    }
    & $exe @prefixArgs @PythonArgs
    if ($LASTEXITCODE -ne 0) {
      $pythonExitCode = $LASTEXITCODE
      Write-Error "Python command failed with exit code $pythonExitCode" -ErrorAction Continue
      return $pythonExitCode
    }
    return 0
  }
  Write-Error "Python 3 executable not found"
  return 127
}

$testScript = Join-Path $PSScriptRoot "resume_task_selftest.py"
$exitCode = Invoke-Python3 -PythonArgs @($testScript)
exit $exitCode
