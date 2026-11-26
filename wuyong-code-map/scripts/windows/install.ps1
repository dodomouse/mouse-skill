$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$skillName = Split-Path -Leaf $skillDir
$scope = "user"
$mode = "link"

function Show-Usage {
    Write-Host "Usage: install.ps1 [--scope user|codex-home|claude-home|gemini-home|repo] [--link|--copy]"
    Write-Host "Default scope is user, which installs to `$env:AISKILL_SKILLS_ROOT or `$HOME\.agents\skills."
    Write-Host "Use --scope codex-home, claude-home, or gemini-home only when a profile-local install is intentional."
    Write-Host "On Windows, --link tries a directory symlink first, then a junction, then copy fallback."
    Write-Host "Use --scope repo to print repo-local guidance without writing into this repository."
}

for ($i = 0; $i -lt $args.Count; $i++) {
    $arg = [string]$args[$i]
    if ($arg -eq "--scope") {
        $i++
        if ($i -ge $args.Count) { throw "--scope requires user, codex-home, claude-home, gemini-home, or repo" }
        $scope = [string]$args[$i]
    } elseif ($arg.StartsWith("--scope=")) {
        $scope = $arg.Substring("--scope=".Length)
    } elseif ($arg -eq "--copy") {
        $mode = "copy"
    } elseif ($arg -eq "--link") {
        $mode = "link"
    } elseif (($arg -eq "-h") -or ($arg -eq "--help")) {
        Show-Usage
        exit 0
    } else {
        throw "Unknown install option: $arg"
    }
}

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

function Claude-Home-Skills-Root {
    if ($env:CLAUDE_CONFIG_DIR) { return (Join-Path $env:CLAUDE_CONFIG_DIR "skills") }
    if ($env:USERPROFILE) { return (Join-Path (Join-Path $env:USERPROFILE ".claude") "skills") }
    if ($HOME) { return (Join-Path (Join-Path $HOME ".claude") "skills") }
    throw "CLAUDE_CONFIG_DIR or a user home directory must be set"
}

function Gemini-Home-Skills-Root {
    if ($env:GEMINI_CLI_HOME) { return (Join-Path $env:GEMINI_CLI_HOME "skills") }
    if ($env:USERPROFILE) { return (Join-Path (Join-Path $env:USERPROFILE ".gemini") "skills") }
    if ($HOME) { return (Join-Path (Join-Path $HOME ".gemini") "skills") }
    throw "GEMINI_CLI_HOME or a user home directory must be set"
}

if ($scope -eq "user") {
    $destRoot = User-Skills-Root
} elseif ($scope -eq "codex-home") {
    $destRoot = Codex-Home-Skills-Root
} elseif ($scope -eq "claude-home") {
    $destRoot = Claude-Home-Skills-Root
} elseif ($scope -eq "gemini-home") {
    $destRoot = Gemini-Home-Skills-Root
} elseif ($scope -eq "repo") {
    Write-Host "Repo-scope install is intentionally not automatic."
    Write-Host "To use repo-local skills, point Codex, Claude Code, or Gemini at: $skillDir"
    Write-Host "To install user-scope: `$env:AISKILL_SKILLS_ROOT = (Join-Path (Join-Path `$HOME '.agents') 'skills'); & '$scriptDir\install.ps1' --scope user"
    exit 0
} else {
    throw "Unsupported --scope: $scope"
}

$destDir = Join-Path $destRoot $skillName
[System.IO.Directory]::CreateDirectory($destRoot) | Out-Null
$canonicalGraphIr = Join-Path (Join-Path (Join-Path (Join-Path $destRoot "wuyong-task-wizard") "internal-runtime") "graph-ir") "unified_graph_ir.py"

function Assert-GraphIrForCopy {
    if (-not (Test-Path -LiteralPath $canonicalGraphIr -PathType Leaf)) {
        throw "Copy installation of $skillName requires wuyong-task-wizard in the same skills root: $canonicalGraphIr"
    }
}

function Test-PathEntry {
    param([string]$Path)
    if (Test-Path -LiteralPath $Path) { return $true }
    $parent = Split-Path -Parent $Path
    $leaf = Split-Path -Leaf $Path
    if (-not [System.IO.Directory]::Exists($parent)) { return $false }
    foreach ($entry in [System.IO.Directory]::EnumerateFileSystemEntries($parent)) {
        if ([string]::Equals([System.IO.Path]::GetFileName($entry), $leaf, [System.StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
    }
    return $false
}

function Write-ManagedMarker {
    param([string]$TargetDir)
    if ($installKind -like "copy*") {
        $marker = @{
            schema_version = "1.0"
            repository = "dodomouse/aiskill"
            skill_name = $skillName
            install_kind = $installKind
            source_path = $skillDir
        } | ConvertTo-Json -Compress
        Set-Content -LiteralPath (Join-Path $TargetDir ".aiskill-managed.json") -Value $marker -Encoding UTF8
    }
}

function Copy-Install {
    param([string]$TargetDir)
    Assert-GraphIrForCopy
    Copy-Item -LiteralPath $skillDir -Destination $TargetDir -Recurse
    Get-ChildItem -LiteralPath $TargetDir -Recurse -Force -Directory | Where-Object { $_.Name -in @("__pycache__", ".pytest_cache", "_artifacts") } | Remove-Item -Recurse -Force
    Get-ChildItem -LiteralPath $TargetDir -Recurse -Force -File -Filter ".DS_Store" | Remove-Item -Force
}

function Link-Install {
    param([string]$TargetDir)
    try {
        New-Item -ItemType SymbolicLink -Path $TargetDir -Target $skillDir -ErrorAction Stop | Out-Null
        return "symlink"
    } catch {
        Write-Warning "Symlink failed for $skillName; trying junction link."
    }

    try {
        New-Item -ItemType Junction -Path $TargetDir -Target $skillDir -ErrorAction Stop | Out-Null
        return "junction"
    } catch {
        Write-Warning "Junction link failed for $skillName; falling back to copy."
    }

    Copy-Install $TargetDir
    return "copy-fallback"
}

$lockPath = Join-Path $destRoot ".$skillName.install.lock"
$backupDir = Join-Path $destRoot ".$skillName.install.backup"
$lockHandle = $null
$lockOwned = $false
$stagingRoot = ""
try {
    try {
        $lockHandle = [System.IO.File]::Open($lockPath, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write, [System.IO.FileShare]::None)
        $lockOwned = $true
    } catch [System.IO.IOException] {
        throw "Active or stale installer lock requires manual recovery: $lockPath"
    }
    if (Test-PathEntry $backupDir) {
        throw "Previous installer backup requires manual recovery: $backupDir"
    }
    foreach ($entry in [System.IO.Directory]::EnumerateFileSystemEntries($destRoot)) {
        $name = [System.IO.Path]::GetFileName($entry)
        if (($name.StartsWith(".$skillName.staging.")) -or
            ($name.StartsWith(".$skillName.install.") -and ($entry -ne $lockPath) -and ($entry -ne $backupDir))) {
            throw "Previous installer staging requires manual recovery: $entry"
        }
    }
    if (Test-PathEntry $destDir) {
        try {
            $existing = (Resolve-Path -LiteralPath $destDir).Path
            $source = (Resolve-Path -LiteralPath $skillDir).Path
            if ($existing -eq $source) {
                Write-Host "$skillName is already installed at: $destDir"
                exit 0
            }
        } catch {
        }
    }

    $stagingRoot = Join-Path $destRoot (".{0}.staging.{1}" -f $skillName, [Guid]::NewGuid().ToString("N"))
    $candidateDir = Join-Path $stagingRoot "payload"
    [System.IO.Directory]::CreateDirectory($stagingRoot) | Out-Null
    $installKind = "symlink"
    if ($mode -eq "copy") {
        Copy-Install $candidateDir
        $installKind = "copy"
    } else {
        $installKind = Link-Install $candidateDir
    }

    Write-ManagedMarker $candidateDir

    $hadExisting = Test-PathEntry $destDir
    if ($hadExisting) {
        Move-Item -LiteralPath $destDir -Destination $backupDir -ErrorAction Stop
    }
    try {
        Move-Item -LiteralPath $candidateDir -Destination $destDir -ErrorAction Stop
    } catch {
        $promotionError = $_
        if ($hadExisting) {
            if (Test-PathEntry $destDir) {
                throw "Install promotion failed and backup restoration requires manual recovery: $backupDir"
            }
            try {
                Move-Item -LiteralPath $backupDir -Destination $destDir -ErrorAction Stop
                Write-Warning "Install promotion failed; previous $skillName install was restored."
            } catch {
                throw "Install promotion failed and backup restoration requires manual recovery: $backupDir"
            }
        }
        throw $promotionError
    }
    if ($hadExisting) {
        Remove-Item -LiteralPath $backupDir -Recurse -Force -ErrorAction Stop
        Write-Host "Uninstalled previous $skillName install at: $destDir"
    }
} finally {
    if ($stagingRoot -and (Test-PathEntry $stagingRoot)) {
        Remove-Item -LiteralPath $stagingRoot -Recurse -Force
    }
    if ($null -ne $lockHandle) { $lockHandle.Dispose() }
    if ($lockOwned -and [System.IO.File]::Exists($lockPath)) { [System.IO.File]::Delete($lockPath) }
}

Write-Host "Installed $skillName to: $destDir ($installKind, scope=$scope)"
Write-Host "Restart or re-run Codex, Claude Code, or Gemini to pick up the new skill."
