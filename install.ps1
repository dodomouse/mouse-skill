$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$installScope = "user"
$externalDependencyMode = "ensure"
for ($i = 0; $i -lt $args.Count; $i++) {
  $arg = [string]$args[$i]
  if (($arg -eq "--scope") -or ($arg -eq "-Scope")) {
    if (($i + 1) -ge $args.Count) { throw "--scope requires user, codex-home, or repo." }
    $installScope = [string]$args[$i + 1]
    $i++
  } elseif ($arg -eq "--check-external-dependencies") {
    $externalDependencyMode = "check"
  } elseif ($arg -eq "--check-superpowers") {
    $externalDependencyMode = "check"
  } elseif (($arg -eq "--plan-external-dependencies") -or ($arg -eq "--dry-run-external-dependencies")) {
    $externalDependencyMode = "plan"
  } elseif ($arg -eq "--plan-superpowers-install") {
    $externalDependencyMode = "plan"
  }
}

if ($installScope -notin @("user", "codex-home", "repo")) {
  throw "Unsupported --scope: $installScope"
}

if (($externalDependencyMode -eq "ensure") -and ($installScope -ne "repo")) {
  $guard = Join-Path (Join-Path $scriptDir "scripts") "migrate_visible_skills.py"
  if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 $guard --apply
  } elseif (Get-Command python3 -ErrorAction SilentlyContinue) {
    & python3 $guard --apply
  } elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python $guard --apply
  } else {
    throw "Python 3 is required to run migrated visible skill guard."
  }
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$target = Join-Path (Join-Path (Join-Path $scriptDir "platform") "windows") "install.ps1"
if (-not (Test-Path $target)) { throw "Missing Windows platform installer: $target" }
& $target @args
