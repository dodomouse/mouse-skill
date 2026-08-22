$ErrorActionPreference = "Stop"
$skillDir = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path))
python "$skillDir/selftests/architecture_map_selftest.py"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
