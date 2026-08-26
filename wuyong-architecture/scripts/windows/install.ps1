$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$skillName = Split-Path -Leaf $skillDir
$scope = "user"
$mode = "link"
function User-Skills-Root {
    if ($env:AISKILL_SKILLS_ROOT) { return $env:AISKILL_SKILLS_ROOT }
    if ($env:USERPROFILE) { return (Join-Path (Join-Path $env:USERPROFILE ".agents") "skills") }
    if ($HOME) { return (Join-Path (Join-Path $HOME ".agents") "skills") }
    throw "AISKILL_SKILLS_ROOT or a user home directory must be set"
}
function Codex-Home-Skills-Root {
    if ($env:CODEX_HOME) { return (Join-Path $env:CODEX_HOME "skills") }
    if ($env:USERPROFILE) { return (Join-Path (Join-Path $env:USERPROFILE ".codex") "skills") }
    if ($HOME) { return (Join-Path (Join-Path $HOME ".codex") "skills") }
    throw "CODEX_HOME or a user home directory must be set"
}
for ($i = 0; $i -lt $args.Count; $i++) {
  $arg = [string]$args[$i]
  if (($arg -eq "--scope") -or ($arg -eq "-Scope")) {
    $i++; if ($i -ge $args.Count) { throw "--scope requires user, codex-home, or repo" }
    $scope = [string]$args[$i]
  } elseif ($arg.StartsWith("--scope=")) { $scope = $arg.Substring("--scope=".Length) }
  elseif ($arg -eq "--copy") { $mode = "copy" }
  elseif ($arg -eq "--link") { $mode = "link" }
  else { throw "Unknown install option: $arg" }
}
if (@("user", "codex-home", "repo") -notcontains $scope) { throw "Unsupported --scope: $scope" }
if ($scope -eq "repo") {
  Write-Host "Repo-scope install is intentionally not automatic."
  Write-Host "To use repo-local skills, point Codex/agent tooling at: $skillDir"
  exit 0
}
$destRoot = if ($scope -eq "codex-home") { Codex-Home-Skills-Root } else { User-Skills-Root }
$destDir = Join-Path $destRoot $skillName
[System.IO.Directory]::CreateDirectory($destRoot) | Out-Null
$sourceResolved = (Resolve-Path -LiteralPath $skillDir).Path
if (Test-Path -LiteralPath $destDir) {
  $existingResolved = (Resolve-Path -LiteralPath $destDir).Path
  if ($existingResolved -eq $sourceResolved) { Write-Host "$skillName is already installed at: $destDir"; exit 0 }
  Remove-Item -LiteralPath $destDir -Recurse -Force
}
if ($mode -eq "copy") {
  Copy-Item -LiteralPath $skillDir -Destination $destDir -Recurse
  $installKind = "copy"
} else {
  try {
    New-Item -ItemType SymbolicLink -Path $destDir -Target $skillDir -ErrorAction Stop | Out-Null
    $installKind = "symlink"
  }
  catch {
    try {
      New-Item -ItemType Junction -Path $destDir -Target $skillDir -ErrorAction Stop | Out-Null
      $installKind = "junction"
    }
    catch {
      Copy-Item -LiteralPath $skillDir -Destination $destDir -Recurse
      $installKind = "copy-fallback"
    }
  }
}
Write-Host "Installed $skillName to: $destDir ($installKind, scope=$scope)"
