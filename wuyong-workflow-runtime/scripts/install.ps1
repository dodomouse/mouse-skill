$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$target = Join-Path (Join-Path $scriptDir "windows") "install.ps1"
& $target @args
