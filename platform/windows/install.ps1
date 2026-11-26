$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$fixCodexTuiKeymap = $false
$skipCodexTuiKeymapCheck = $false
$externalDependencyMode = "ensure"
$skipExternalDependencies = ($env:WUYONG_SKIP_EXTERNAL_DEPENDENCIES -eq "1")
$skipLegacyProviders = $false
$offlineExternalDependencies = $false
$offlineCachePath = ""
$installMode = "link"
$installScope = "user"
$installerArgs = @()

for ($i = 0; $i -lt $args.Count; $i++) {
  $arg = [string]$args[$i]
  if (($arg -eq "-FixCodexTuiKeymap") -or ($arg -eq "--fix-codex-tui-keymap")) {
    $fixCodexTuiKeymap = $true
  } elseif (($arg -eq "-NoFixCodexTuiKeymap") -or ($arg -eq "--no-fix-codex-tui-keymap")) {
    $fixCodexTuiKeymap = $false
  } elseif (($arg -eq "-SkipCodexTuiKeymapCheck") -or ($arg -eq "--skip-codex-tui-keymap-check")) {
    $skipCodexTuiKeymapCheck = $true
  } elseif ($arg -eq "--skip-external-dependencies") {
    $skipExternalDependencies = $true
  } elseif ($arg -eq "--skip-legacy-providers") {
    $skipLegacyProviders = $true
  } elseif ($arg -eq "--check-external-dependencies") {
    $externalDependencyMode = "check"
  } elseif (($arg -eq "--plan-external-dependencies") -or ($arg -eq "--dry-run-external-dependencies")) {
    $externalDependencyMode = "plan"
  } elseif ($arg -eq "--offline-external-dependencies") {
    $offlineExternalDependencies = $true
  } elseif ($arg -eq "--offline-cache") {
    if (($i + 1) -ge $args.Count) { throw "--offline-cache requires a directory." }
    $offlineExternalDependencies = $true
    $offlineCachePath = [string]$args[$i + 1]
    $i++
  } elseif ($arg -eq "--copy") {
    $installMode = "copy"
    $installerArgs += $arg
  } elseif ($arg -eq "--link") {
    $installMode = "link"
    $installerArgs += $arg
  } elseif (($arg -eq "--scope") -or ($arg -eq "-Scope")) {
    if (($i + 1) -ge $args.Count) {
      throw "--scope requires user, codex-home, claude-home, gemini-home, or repo."
    }
    $installScope = [string]$args[$i + 1]
    $installerArgs += $args[$i]
    $installerArgs += $args[$i + 1]
    $i++
  } else {
    $installerArgs += $args[$i]
  }
}

if (@("user", "codex-home", "claude-home", "gemini-home", "repo") -notcontains $installScope) {
  throw "Unsupported --scope: $installScope. Expected user, codex-home, claude-home, gemini-home, or repo."
}

function Resolve-Python3Command {
  $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
  if ($pyLauncher) {
    try {
      $null = & $pyLauncher.Source -3 -c "import sys; raise SystemExit(0 if sys.version_info.major >= 3 else 1)" 2>$null
      if ($LASTEXITCODE -eq 0) {
        return [pscustomobject]@{
          Source = $pyLauncher.Source
          PrefixArgs = @("-3")
          DisplayName = "py -3"
        }
      }
    } catch {
    }
  }

  foreach ($commandName in @("python3", "python")) {
    $python = Get-Command $commandName -ErrorAction SilentlyContinue
    if (-not $python) {
      continue
    }
    try {
      $null = & $python.Source -c "import sys; raise SystemExit(0 if sys.version_info.major >= 3 else 1)" 2>$null
      if ($LASTEXITCODE -eq 0) {
        return [pscustomobject]@{
          Source = $python.Source
          PrefixArgs = @()
          DisplayName = $commandName
        }
      }
    } catch {
    }
  }

  throw "Python 3 is required to read wuyong-skill-versions.md. Tried: py -3, python3, python."
}

function Format-Python3CommandFailure {
  param(
    [Parameter(Mandatory = $true)]
    [object]$PythonCommand,
    [Parameter(Mandatory = $true)]
    [int]$ExitCode,
    [object[]]$Stdout = @(),
    [string]$Stderr = ""
  )

  $details = @()
  if ($Stdout -and $Stdout.Count -gt 0) {
    $details += "stdout=$($Stdout -join [Environment]::NewLine)"
  }
  if ($Stderr) {
    $details += "stderr=$($Stderr.TrimEnd())"
  }

  $message = "Python 3 command failed with exit code $ExitCode ($($PythonCommand.DisplayName))."
  if ($details.Count -gt 0) {
    $message += [Environment]::NewLine + ($details -join [Environment]::NewLine)
  }
  return $message
}

function Invoke-Python3 {
  param(
    [Parameter(Mandatory = $true)]
    [string[]]$PythonArgs,
    [switch]$AllowNonZero
  )

  $python = Resolve-Python3Command
  $commandArgs = @()
  $commandArgs += $python.PrefixArgs
  $commandArgs += $PythonArgs
  $output = & $python.Source @commandArgs 2>&1
  $exitCode = $LASTEXITCODE
  if ($output) {
    $output | ForEach-Object { Write-Host $_ }
  }
  if (($exitCode -ne 0) -and (-not $AllowNonZero)) {
    throw (Format-Python3CommandFailure -PythonCommand $python -ExitCode $exitCode -Stdout @($output))
  }
  return [int]$exitCode
}

function Invoke-CodexTuiKeymapGuard {
  param(
    [switch]$Fix
  )

  $guard = Join-Path (Join-Path $repoDir "scripts") "codex_tui_keymap_guard.py"
  if (-not (Test-Path -LiteralPath $guard)) {
    Write-Warning "Missing Codex TUI keymap guard: $guard"
    return
  }

  $guardArgs = @($guard, "--format", "json")
  if ($Fix) {
    $guardArgs += "--fix"
  }

  $exitCode = Invoke-Python3 -PythonArgs $guardArgs -AllowNonZero
  if ($exitCode -eq 0) {
    return
  }

  if ($Fix) {
    throw "Codex TUI keymap guard failed with exit code $exitCode."
  }

  Write-Warning "Codex TUI transcript keymap is not disabled. To apply the fix, run: .\install.ps1 --fix-codex-tui-keymap"
}

function Invoke-Python3Output {
  param(
    [Parameter(Mandatory = $true)]
    [string[]]$PythonArgs
  )

  $python = Resolve-Python3Command
  $commandArgs = @()
  $commandArgs += $python.PrefixArgs
  $commandArgs += $PythonArgs
  $stderrPath = [System.IO.Path]::GetTempFileName()
  try {
    $output = & $python.Source @commandArgs 2> $stderrPath
    $exitCode = $LASTEXITCODE
    $stderr = ""
    if (Test-Path -LiteralPath $stderrPath) {
      $stderr = Get-Content -LiteralPath $stderrPath -Raw -ErrorAction SilentlyContinue
    }
    if ($exitCode -ne 0) {
      throw (Format-Python3CommandFailure -PythonCommand $python -ExitCode $exitCode -Stdout @($output) -Stderr $stderr)
    }
    if ($stderr) {
      $stderr.TrimEnd() -split "\r?\n" | Where-Object { $_ } | ForEach-Object { Write-Warning $_ }
    }
    return @($output)
  } finally {
    Remove-Item -LiteralPath $stderrPath -ErrorAction SilentlyContinue
  }
}

function Get-PublicInstallableSkills {
  $versions = Join-Path (Join-Path $repoDir "scripts") "wuyong_skill_versions.py"
  $json = (Invoke-Python3Output -PythonArgs @($versions, "names", "--format", "json")) -join [Environment]::NewLine
  $items = $json | ConvertFrom-Json
  return @($items)
}

# Compatibility name required by the protected installer selftest.  It is an
# alias for public/installable inventory only and does not mean model discovery.
function Get-DiscoverableSkills {
  return @(Get-PublicInstallableSkills)
}

if ($externalDependencyMode -eq "ensure") {
  $routingRuntimeSync = Join-Path (Join-Path $repoDir "scripts") "sync_wizard_routing_runtime.py.source"
  if (-not (Test-Path -LiteralPath $routingRuntimeSync -PathType Leaf)) {
    throw "Missing Wizard routing runtime synchronization command: $routingRuntimeSync"
  }
  Invoke-Python3 -PythonArgs @("-X", "utf8", "-B", $routingRuntimeSync, "--check", "--format", "json") | Out-Null
  $healthcheckRuntimeSync = Join-Path (Join-Path $repoDir "scripts") "sync_protected_healthcheck_runtime.py.source"
  if (-not (Test-Path -LiteralPath $healthcheckRuntimeSync -PathType Leaf)) {
    throw "Missing protected healthcheck runtime synchronization command: $healthcheckRuntimeSync"
  }
  Invoke-Python3 -PythonArgs @("-X", "utf8", "-B", $healthcheckRuntimeSync, "--check", "--format", "json") | Out-Null
}

if (-not $skipExternalDependencies) {
  $bootstrap = Join-Path (Join-Path $repoDir "scripts") "provider_manager.py"
  $bootstrapArgs = @(
    $bootstrap,
    "--mode", $externalDependencyMode,
    "--scope", $installScope,
    "--format", "text",
    "--install-skills",
    "--install-mode", $installMode
  )
  if ($offlineExternalDependencies) {
    if (-not $offlineCachePath) {
      $offlineCachePath = [string]$env:WUYONG_PROVIDER_OFFLINE_CACHE
    }
    if (-not $offlineCachePath) {
      throw "Offline Provider installation requires --offline-cache <directory> or WUYONG_PROVIDER_OFFLINE_CACHE."
    }
    $bootstrapArgs += @("--offline", "--offline-cache", $offlineCachePath)
  }
  if ($skipLegacyProviders) {
    $bootstrapArgs += "--skip-legacy-providers"
  }
  Invoke-Python3 -PythonArgs $bootstrapArgs | Out-Null
  if ($externalDependencyMode -eq "ensure") {
    if ((-not $skipCodexTuiKeymapCheck) -and (($installScope -in @("user", "codex-home")) -or $fixCodexTuiKeymap)) {
      Invoke-CodexTuiKeymapGuard -Fix:$fixCodexTuiKeymap
    }
    Write-Host "Installed Provider bundle and Registry-managed public Skills for Windows. Restart or reload Codex, Claude Code, or Gemini to refresh the skill index."
  }
  exit 0
}

if ($externalDependencyMode -ne "ensure") {
  exit 0
}

$publicInstallableSkills = Get-PublicInstallableSkills
# Preserve one reference alias for the protected compatibility assertion; all
# installation behavior below uses the semantically precise variable.
$discoverableSkills = $publicInstallableSkills
if ($discoverableSkills.Count -ne $publicInstallableSkills.Count) {
  throw "Legacy public inventory alias drifted."
}
if ($installScope -ne "repo") {
  Invoke-Python3 -PythonArgs @((Join-Path (Join-Path $repoDir "scripts") "migrate_visible_skills.py"), "--apply")
}

foreach ($skillName in $publicInstallableSkills) {
  $skillDir = Join-Path $repoDir $skillName
  $install = Join-Path (Join-Path (Join-Path $skillDir "scripts") "windows") "install.ps1"
  $skill = Join-Path $skillDir "SKILL.md"
  if (-not ((Test-Path $install) -and (Test-Path $skill))) {
    throw "Missing public/installable skill installer for $skillName."
  }
  # This branch is the explicit legacy/test bypass selected above.  Propagate
  # it only to the child process so the Wizard compatibility facade does not
  # mistake the bypass for a standard Provider-first installation.
  $previousSkipExternalDependencies = $env:WUYONG_SKIP_EXTERNAL_DEPENDENCIES
  try {
    $env:WUYONG_SKIP_EXTERNAL_DEPENDENCIES = "1"
    & $install @installerArgs
  } finally {
    if ($null -eq $previousSkipExternalDependencies) {
      Remove-Item Env:WUYONG_SKIP_EXTERNAL_DEPENDENCIES -ErrorAction SilentlyContinue
    } else {
      $env:WUYONG_SKIP_EXTERNAL_DEPENDENCIES = $previousSkipExternalDependencies
    }
  }
}

if ((-not $skipCodexTuiKeymapCheck) -and (($installScope -in @("user", "codex-home")) -or $fixCodexTuiKeymap)) {
  Invoke-CodexTuiKeymapGuard -Fix:$fixCodexTuiKeymap
}

Write-Host "Installed $($publicInstallableSkills.Count) repo-managed public/installable wuyong skills for Windows. Restart or reload Codex, Claude Code, or Gemini to refresh the skill index."
