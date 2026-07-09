$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$fixCodexTuiKeymap = $false
$skipCodexTuiKeymapCheck = $false
$installerArgs = @()

for ($i = 0; $i -lt $args.Count; $i++) {
  $arg = [string]$args[$i]
  if (($arg -eq "-FixCodexTuiKeymap") -or ($arg -eq "--fix-codex-tui-keymap")) {
    $fixCodexTuiKeymap = $true
  } elseif (($arg -eq "-NoFixCodexTuiKeymap") -or ($arg -eq "--no-fix-codex-tui-keymap")) {
    $fixCodexTuiKeymap = $false
  } elseif (($arg -eq "-SkipCodexTuiKeymapCheck") -or ($arg -eq "--skip-codex-tui-keymap-check")) {
    $skipCodexTuiKeymapCheck = $true
  } else {
    $installerArgs += $args[$i]
  }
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

function Get-DiscoverableSkills {
  $versions = Join-Path (Join-Path $repoDir "scripts") "wuyong_skill_versions.py"
  $json = (Invoke-Python3Output -PythonArgs @($versions, "names", "--format", "json")) -join [Environment]::NewLine
  $items = $json | ConvertFrom-Json
  return @($items)
}

$discoverableSkills = Get-DiscoverableSkills
Invoke-Python3 -PythonArgs @((Join-Path (Join-Path $repoDir "scripts") "migrate_visible_skills.py"), "--apply")

foreach ($skillName in $discoverableSkills) {
  $skillDir = Join-Path $repoDir $skillName
  $install = Join-Path (Join-Path (Join-Path $skillDir "scripts") "windows") "install.ps1"
  $skill = Join-Path $skillDir "SKILL.md"
  if (-not ((Test-Path $install) -and (Test-Path $skill))) {
    throw "Missing discoverable skill installer for $skillName."
  }
  & $install @installerArgs
}

if (-not $skipCodexTuiKeymapCheck) {
  Invoke-CodexTuiKeymapGuard -Fix:$fixCodexTuiKeymap
}

Write-Host "Installed $($discoverableSkills.Count) repo-managed discoverable wuyong skills for Windows. Restart or rerun Codex to refresh the skill index."
