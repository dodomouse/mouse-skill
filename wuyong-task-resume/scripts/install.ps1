$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path (Join-Path $scriptDir "windows") "install.ps1") @args
