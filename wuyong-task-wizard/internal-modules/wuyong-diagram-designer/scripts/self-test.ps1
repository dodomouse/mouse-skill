$ErrorActionPreference = "Stop"
$ModuleDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)

function Invoke-PythonSelftest {
    param([Parameter(Mandatory = $true)][string]$Path)

    & py -3 $Path
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}

Invoke-PythonSelftest "$ModuleDir/selftests/test_diagram_renderer.py"
Invoke-PythonSelftest "$ModuleDir/selftests/test_diagram_validator.py"
Invoke-PythonSelftest "$ModuleDir/selftests/test_diagram_patcher.py"
Invoke-PythonSelftest "$ModuleDir/selftests/test_bundled_archify_entrypoint.py"
Invoke-PythonSelftest "$ModuleDir/selftests/test_run_bundled_archify.py"

Write-Output "PASS wuyong-diagram-designer self-test"
