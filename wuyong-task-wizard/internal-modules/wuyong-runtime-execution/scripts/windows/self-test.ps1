$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$shared = Join-Path (Split-Path -Parent $scriptDir) "self-test.ps1"
& $shared @args
