$ErrorActionPreference = "Stop"

Set-Location (Join-Path (Join-Path $PSScriptRoot "..") "..")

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
    $command = Get-Command $exe -ErrorAction SilentlyContinue
    if ($null -eq $command) {
      continue
    }
    & $exe @prefixArgs @PythonArgs
    if ($LASTEXITCODE -ne 0) {
      Write-Error "Python command failed with exit code $LASTEXITCODE"
      return $LASTEXITCODE
    }
    return 0
  }
  Write-Error "Python 3 executable not found"
  return 127
}

$exitCode = Invoke-Python3 -PythonArgs @("test/test_check_version_skill.py")
exit $exitCode
