$ErrorActionPreference = "Stop"

$state = Join-Path $env:TEMP "wuyong-loop-task-state.json"
$planDir = Join-Path $env:TEMP "wuyong-loop-task-plan"
$evaluation = Join-Path $env:TEMP "wuyong-loop-task-evaluation.json"
Remove-Item -LiteralPath $state -ErrorAction SilentlyContinue
Remove-Item -LiteralPath ($state -replace '\.json$', '.md') -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $evaluation -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $planDir -Recurse -Force -ErrorAction SilentlyContinue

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

$rc = Invoke-Python3 -PythonArgs @("wuyong-loop-task/scripts/loop_task.py", "init-state", "--contract", "wuyong-loop-task/selftests/valid-loop-task-contract.json", "--output", $state, "--format", "json")
if ($rc -ne 0) { throw "init-state failed" }
$rc = Invoke-Python3 -PythonArgs @("wuyong-loop-task/scripts/loop_task.py", "plan-next", "--contract", "wuyong-loop-task/selftests/valid-loop-task-contract.json", "--state", $state, "--output-dir", $planDir, "--format", "json")
if ($rc -ne 0) { throw "plan-next failed" }
$rc = Invoke-Python3 -PythonArgs @("wuyong-loop-task/scripts/loop_task.py", "validate-worker-result", "--contract", "wuyong-loop-task/selftests/valid-loop-task-contract.json", "--state", $state, "--result", "wuyong-loop-task/selftests/valid-worker-result.json", "--format", "json")
if ($rc -ne 0) { throw "valid-worker-result failed" }

$rc = Invoke-Python3 -AllowFailure -PythonArgs @("wuyong-loop-task/scripts/loop_task.py", "validate-worker-result", "--contract", "wuyong-loop-task/selftests/valid-loop-task-contract.json", "--state", $state, "--result", "wuyong-loop-task/selftests/invalid-worker-self-graded-done.json", "--format", "json")
if ($rc -eq 0) { throw "invalid-worker-self-graded-done unexpectedly passed" }

$rc = Invoke-Python3 -PythonArgs @("wuyong-loop-task/scripts/loop_task.py", "evaluate-iteration", "--contract", "wuyong-loop-task/selftests/valid-loop-task-contract.json", "--state", $state, "--result", "wuyong-loop-task/selftests/valid-worker-result.json", "--output", $evaluation, "--format", "json")
if ($rc -ne 0) { throw "evaluate-iteration failed" }
$rc = Invoke-Python3 -PythonArgs @("wuyong-loop-task/scripts/loop_task.py", "status", "--state", $state, "--format", "json")
if ($rc -ne 0) { throw "status failed" }

Write-Output "PASS wuyong-loop-task self-test"
