$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$moduleDir = Split-Path -Parent $scriptDir
$tmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("wuyong-runtime-execution-selftest-" + [System.Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null

function Invoke-Python3 {
    param([string[]]$PythonArgs, [switch]$AllowFailure)
    $cmd = Get-Command py -ErrorAction SilentlyContinue
    if ($null -ne $cmd) {
        & $cmd.Source -3 @PythonArgs
        $rc = $LASTEXITCODE
    } else {
        $cmd = Get-Command python -ErrorAction SilentlyContinue
        if ($null -eq $cmd) { $cmd = Get-Command python3 -ErrorAction SilentlyContinue }
        if ($null -eq $cmd) { throw "python, py, or python3 is required" }
        & $cmd.Source @PythonArgs
        $rc = $LASTEXITCODE
    }
    if (($rc -ne 0) -and (-not $AllowFailure)) { throw "Python command failed with exit code ${rc}: $($PythonArgs -join ' ')" }
    return $rc
}

function Resolve-Python3Prefix {
    $cmd = Get-Command py -ErrorAction SilentlyContinue
    if ($null -ne $cmd) { return @($cmd.Source, "-3") }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $cmd) { $cmd = Get-Command python3 -ErrorAction SilentlyContinue }
    if ($null -eq $cmd) { throw "python, py, or python3 is required" }
    return @($cmd.Source)
}

$workUnit = Join-Path $tmpDir "work-unit.json"
$result = Join-Path $tmpDir "result.json"
$stateFile = Join-Path $tmpDir "state.txt"
$artifactRoot = Join-Path $tmpDir "artifacts"
$pythonPrefix = Resolve-Python3Prefix
$payloadCommand = @($pythonPrefix) + @("-c", "from pathlib import Path; import sys; print('fake-token-secret'); Path(sys.argv[1]).write_text('runtime-state-changed', encoding='utf-8')", $stateFile)

$payload = @{
    id = "selftest-execute-command"
    action = "execute_command"
    target = "backend process"
    allowed_paths = @((Split-Path -Parent $stateFile))
    params = @{
        command = $payloadCommand
        cwd = (Split-Path -Parent $stateFile)
        artifact_root = $artifactRoot
        allowed_paths = @((Split-Path -Parent $stateFile))
        state_files = @($stateFile)
        timeout_seconds = 10
    }
}
$payload | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $workUnit -Encoding UTF8

Invoke-Python3 -PythonArgs @((Join-Path $moduleDir "scripts/executor.py"), "validate-work-unit", "--work-unit", $workUnit, "--format", "json") | Out-Null
Invoke-Python3 -PythonArgs @((Join-Path $moduleDir "scripts/executor.py"), "execute-work-unit", "--work-unit", $workUnit, "--output", $result, "--format", "json") | Out-Null

$rawResult = Get-Content -LiteralPath $result -Raw
$data = $rawResult | ConvertFrom-Json
try {
    if ($data.success -ne $true) { throw "execution did not succeed" }
    if ($data.execution_claim -ne "executed") { throw "execution_claim was not executed" }
    if ((Get-Content -LiteralPath $stateFile -Raw) -ne "runtime-state-changed") { throw "state file did not change" }
    if ($null -ne $data.observation.logs.stdout_preview) { throw "stdout_preview leaked into result" }
    if ($null -ne $data.observation.logs.stderr_preview) { throw "stderr_preview leaked into result" }
    if ($rawResult.Contains("fake-token-secret")) { throw "raw stdout leaked into result JSON" }
    if ($data.observation.logs.stdout_bytes -le 0) { throw "stdout metadata missing" }
} finally {
    Remove-Item -LiteralPath $tmpDir -Recurse -Force -ErrorAction SilentlyContinue
}

Invoke-Python3 -PythonArgs @((Join-Path $moduleDir "selftests/runtime_execution_boundary_cases.py")) | Out-Null

Write-Output "PASS wuyong-runtime-execution self-test"
