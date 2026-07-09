$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Parent = Split-Path -Parent $ScriptDir
& (Join-Path $Parent "self-test.ps1")
