$ErrorActionPreference = "Stop"
$ModuleDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)

py -3 "$ModuleDir/selftests/test_diagram_renderer.py"
py -3 "$ModuleDir/selftests/test_diagram_validator.py"
py -3 "$ModuleDir/selftests/test_diagram_patcher.py"

Write-Output "PASS wuyong-diagram-designer self-test"
