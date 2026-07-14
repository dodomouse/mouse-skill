$ErrorActionPreference = "Stop"

$state = Join-Path $env:TEMP "wuyong-loop-task-state.json"
Remove-Item -LiteralPath $state -ErrorAction SilentlyContinue
Remove-Item -LiteralPath ($state -replace '\.json$', '.md') -ErrorAction SilentlyContinue

function Invoke-Python3 {
    param(
        [string[]]$PythonArgs,
        [switch]$AllowFailure
    )

    $cmd = Get-Command py -ErrorAction SilentlyContinue
    if ($null -ne $cmd) {
        & $cmd.Source -3 @PythonArgs | Out-Host
        $rc = $LASTEXITCODE
        if (($rc -ne 0) -and (-not $AllowFailure)) {
            throw "Python command failed with exit code ${rc}: $($PythonArgs -join ' ')"
        }
        return $rc
    }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $cmd) { $cmd = Get-Command python3 -ErrorAction SilentlyContinue }
    if ($null -eq $cmd) { throw "python, py, or python3 is required" }
    & $cmd.Source @PythonArgs | Out-Host
    $rc = $LASTEXITCODE
    if (($rc -ne 0) -and (-not $AllowFailure)) {
        throw "Python command failed with exit code ${rc}: $($PythonArgs -join ' ')"
    }
    return $rc
}

$rc = Invoke-Python3 -PythonArgs @("wuyong-loop-task/scripts/loop_task.py", "validate-contract", "--contract", "wuyong-loop-task/selftests/valid-loop-task-contract.json", "--format", "json")
if ($rc -ne 0) { throw "valid-loop-task-contract failed" }

$rc = Invoke-Python3 -AllowFailure -PythonArgs @("wuyong-loop-task/scripts/loop_task.py", "validate-contract", "--contract", "wuyong-loop-task/selftests/invalid-no-evaluator.json", "--format", "json")
if ($rc -eq 0) { throw "invalid-no-evaluator unexpectedly passed" }
$rc = Invoke-Python3 -AllowFailure -PythonArgs @("wuyong-loop-task/scripts/loop_task.py", "validate-contract", "--contract", "wuyong-loop-task/selftests/invalid-auto-execution.json", "--format", "json")
if ($rc -eq 0) { throw "invalid-auto-execution unexpectedly passed" }
$rc = Invoke-Python3 -AllowFailure -PythonArgs @("wuyong-loop-task/scripts/loop_task.py", "validate-contract", "--contract", "wuyong-loop-task/selftests/invalid-no-budget.json", "--format", "json")
if ($rc -eq 0) { throw "invalid-no-budget unexpectedly passed" }
$rc = Invoke-Python3 -AllowFailure -PythonArgs @("wuyong-loop-task/scripts/loop_task.py", "validate-contract", "--contract", "wuyong-loop-task/selftests/invalid-no-human-checkpoint.json", "--format", "json")
if ($rc -eq 0) { throw "invalid-no-human-checkpoint unexpectedly passed" }

$rc = Invoke-Python3 -AllowFailure -PythonArgs @("wuyong-loop-task/scripts/loop_task.py", "init-state", "--contract", "wuyong-loop-task/selftests/valid-loop-task-contract.json", "--output", $state, "--format", "json")
if ($rc -eq 0) { throw "legacy init-state unexpectedly bypassed wizard admission" }
if (Test-Path -LiteralPath $state) { throw "legacy init-state created an artifact before wizard admission" }

$rc = Invoke-Python3 -AllowFailure -PythonArgs @("-m", "unittest", "discover", "-s", "test", "-p", "test_loop_task_workflow_adapter.py", "-v")
if ($rc -ne 0) { throw "workflow adapter contract tests failed" }

Write-Output "PASS wuyong-loop-task self-test"
