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
Invoke-PythonSelftest "$ModuleDir/selftests/test_archify_adapter.py"
Invoke-PythonSelftest "$ModuleDir/selftests/test_diagram_capability.py"
Invoke-PythonSelftest "$ModuleDir/selftests/test_archify_boundary.py"
Invoke-PythonSelftest "$ModuleDir/selftests/test_diagram_verification.py"
Invoke-PythonSelftest "$ModuleDir/selftests/test_diagram_compatibility.py"

Write-Output "PASS wuyong-diagram-designer self-test"
