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
  } elseif (($arg -eq "--plan-external-dependencies") -or ($arg -eq "--dry-run-external-dependencies")) {
    $externalDependencyMode = "plan"
  }
}

if ($installScope -notin @("user", "codex-home", "repo")) {
  throw "Unsupported --scope: $installScope"
}

function Resolve-Python3Command {
  $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
  if ($pyLauncher) {
    try {
      $null = & $pyLauncher.Source -3 -c "import sys; raise SystemExit(0 if sys.version_info.major >= 3 else 1)" 2>$null
      if ($LASTEXITCODE -eq 0) {
        return [pscustomobject]@{ Source = $pyLauncher.Source; PrefixArgs = @("-3") }
      }
    } catch {
    }
  }

  foreach ($commandName in @("python3", "python")) {
    $candidate = Get-Command $commandName -ErrorAction SilentlyContinue
    if (-not $candidate) { continue }
    try {
      $null = & $candidate.Source -c "import sys; raise SystemExit(0 if sys.version_info.major >= 3 else 1)" 2>$null
      if ($LASTEXITCODE -eq 0) {
        return [pscustomobject]@{ Source = $candidate.Source; PrefixArgs = @() }
      }
    } catch {
    }
  }

  throw "Python 3 is required to run migrated visible skill guard. Tried: py -3, python3, python."
}

if ($externalDependencyMode -eq "ensure") {
  $routingRuntimeSync = Join-Path (Join-Path $scriptDir "scripts") "sync_wizard_routing_runtime.py.source"
  if (-not (Test-Path -LiteralPath $routingRuntimeSync -PathType Leaf)) {
    throw "Missing Wizard routing runtime synchronization command: $routingRuntimeSync"
  }
  $python = Resolve-Python3Command
  $commandArguments = @()
  $commandArguments += $python.PrefixArgs
  $commandArguments += @("-X", "utf8", "-B", $routingRuntimeSync, "--check", "--format", "json")
  & $python.Source @commandArguments
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

  $healthcheckRuntimeSync = Join-Path (Join-Path $scriptDir "scripts") "sync_protected_healthcheck_runtime.py.source"
  if (-not (Test-Path -LiteralPath $healthcheckRuntimeSync -PathType Leaf)) {
    throw "Missing protected healthcheck runtime synchronization command: $healthcheckRuntimeSync"
  }
  $commandArguments = @()
  $commandArguments += $python.PrefixArgs
  $commandArguments += @("-X", "utf8", "-B", $healthcheckRuntimeSync, "--check", "--format", "json")
  & $python.Source @commandArguments
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

if (($externalDependencyMode -eq "ensure") -and ($installScope -ne "repo")) {
  $guard = Join-Path (Join-Path $scriptDir "scripts") "migrate_visible_skills.py"
  $python = Resolve-Python3Command
  $commandArguments = @()
  $commandArguments += $python.PrefixArgs
  $commandArguments += @($guard, "--apply")
  & $python.Source @commandArguments
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$target = Join-Path (Join-Path (Join-Path $scriptDir "platform") "windows") "install.ps1"
if (-not (Test-Path $target)) { throw "Missing Windows platform installer: $target" }
& $target @args
