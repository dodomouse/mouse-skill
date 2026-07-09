$ErrorActionPreference = "Stop"

$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
& (Join-Path (Join-Path $root "scripts") "self-test.ps1")
