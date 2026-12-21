$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$skillName = Split-Path -Leaf $skillDir
$scope = "user"
$mode = "link"
$dryRun = $false

function Show-Usage {
    Write-Host "Usage: install.ps1 [--scope user|codex-home|claude-home|gemini-home|repo] [--link|--copy] [--dry-run]"
}

for ($index = 0; $index -lt $args.Count; $index++) {
    $argument = [string]$args[$index]
    if ($argument -eq "--scope") {
        $index++
        if ($index -ge $args.Count) { throw "--scope requires user, codex-home, claude-home, gemini-home, or repo" }
        $scope = [string]$args[$index]
    } elseif ($argument.StartsWith("--scope=")) {
        $scope = $argument.Substring("--scope=".Length)
    } elseif ($argument -eq "--dry-run") {
        $dryRun = $true
    } elseif ($argument -eq "--copy") {
        $mode = "copy"
    } elseif ($argument -eq "--link") {
        $mode = "link"
    } elseif (($argument -eq "-h") -or ($argument -eq "--help")) {
        Show-Usage
        exit 0
    } else {
        throw "Unknown install option: $argument"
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
    Write-Host "Point Codex, Claude Code, or Gemini at this skill directory: $skillDir"
    exit 0
} else {
    throw "Unsupported --scope: $scope"
}

$destRoot = [System.IO.Path]::GetFullPath($destRoot)
if ($dryRun) {
    Write-Host "Would install $skillName from: $skillDir"
    Write-Host "Selected destination: $(Join-Path $destRoot $skillName) ($mode, scope=$scope)"
    exit 0
}
[System.IO.Directory]::CreateDirectory($destRoot) | Out-Null
$destRootPrefix = $destRoot.TrimEnd([System.IO.Path]::DirectorySeparatorChar, [System.IO.Path]::AltDirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar

function Assert-InInstallRoot {
    param([string]$Path)
    $resolved = [System.IO.Path]::GetFullPath($Path)
    if (-not $resolved.StartsWith($destRootPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Installer path escapes the selected skills root: $resolved"
    }
    return $resolved
}

$destDir = Assert-InInstallRoot (Join-Path $destRoot $skillName)
$lockPath = Assert-InInstallRoot (Join-Path $destRoot ".$skillName.install.lock")
$backupDir = Assert-InInstallRoot (Join-Path $destRoot ".$skillName.install.backup")
$stagingRoot = ""
$lockHandle = $null
$lockOwned = $false

function Test-PathEntry {
    param([string]$Path)
    if (Test-Path -LiteralPath $Path) { return $true }
    $parent = Split-Path -Parent $Path
    if (-not [System.IO.Directory]::Exists($parent)) { return $false }
    $leaf = Split-Path -Leaf $Path
    foreach ($entry in [System.IO.Directory]::EnumerateFileSystemEntries($parent)) {
        if ([string]::Equals([System.IO.Path]::GetFileName($entry), $leaf, [System.StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
    }
    return $false
}

function Copy-SkillPayload {
    param([string]$TargetDir, [string]$InstallKind)
    $target = Assert-InInstallRoot $TargetDir
    Copy-Item -LiteralPath $skillDir -Destination $target -Recurse -ErrorAction Stop
    Get-ChildItem -LiteralPath $target -Recurse -Force -Directory |
        Where-Object { $_.Name -in @("__pycache__", ".pytest_cache", "_artifacts") } |
        ForEach-Object {
            $owned = Assert-InInstallRoot $_.FullName
            Remove-Item -LiteralPath $owned -Recurse -Force -ErrorAction Stop
        }
    Get-ChildItem -LiteralPath $target -Recurse -Force -File -Filter ".DS_Store" |
        ForEach-Object { Remove-Item -LiteralPath (Assert-InInstallRoot $_.FullName) -Force -ErrorAction Stop }
    $marker = @{
        schema_version = "1.0"
        repository = "dodomouse/aiskill"
        skill_name = $skillName
        install_kind = $InstallKind
        source_path = $skillDir
    } | ConvertTo-Json -Compress
    Set-Content -LiteralPath (Assert-InInstallRoot (Join-Path $target ".aiskill-managed.json")) -Value $marker -Encoding UTF8
}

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
        if ([System.IO.Path]::GetFileName($entry).StartsWith(".$skillName.staging.")) {
            throw "Previous installer staging requires manual recovery: $entry"
        }
    }
    if (Test-PathEntry $destDir) {
        try {
            $destinationItem = Get-Item -LiteralPath $destDir -Force -ErrorAction Stop
            $destinationIsLink = ($destinationItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0
            $samePath = (Resolve-Path -LiteralPath $destDir).Path -eq (Resolve-Path -LiteralPath $skillDir).Path
            if ($samePath -and -not (($mode -eq "copy") -and $destinationIsLink)) {
                Write-Host "$skillName is already installed at: $destDir"
                exit 0
            }
        } catch {
        }
    }

    $stagingRoot = Assert-InInstallRoot (Join-Path $destRoot (".{0}.staging.{1}" -f $skillName, [Guid]::NewGuid().ToString("N")))
    [System.IO.Directory]::CreateDirectory($stagingRoot) | Out-Null
    $candidateDir = Assert-InInstallRoot (Join-Path $stagingRoot "payload")
    $installKind = ""
    if ($mode -eq "copy") {
        $installKind = "copy"
        Copy-SkillPayload $candidateDir $installKind
    } else {
        try {
            New-Item -ItemType SymbolicLink -Path $candidateDir -Target $skillDir -ErrorAction Stop | Out-Null
            $installKind = "symlink"
        } catch {
            try {
                New-Item -ItemType Junction -Path $candidateDir -Target $skillDir -ErrorAction Stop | Out-Null
                $installKind = "junction"
            } catch {
                $installKind = "copy-fallback"
                Copy-SkillPayload $candidateDir $installKind
            }
        }
    }

    $hadExisting = Test-PathEntry $destDir
    if ($hadExisting) {
        $null = Assert-InInstallRoot $destDir
        $null = Assert-InInstallRoot $backupDir
        Move-Item -LiteralPath $destDir -Destination $backupDir -ErrorAction Stop
    }
    try {
        $null = Assert-InInstallRoot $candidateDir
        $null = Assert-InInstallRoot $destDir
        Move-Item -LiteralPath $candidateDir -Destination $destDir -ErrorAction Stop
    } catch {
        $promotionError = $_
        if ($hadExisting -and -not (Test-PathEntry $destDir)) {
            Move-Item -LiteralPath (Assert-InInstallRoot $backupDir) -Destination (Assert-InInstallRoot $destDir) -ErrorAction Stop
        }
        throw $promotionError
    }
    if ($hadExisting) {
        Remove-Item -LiteralPath (Assert-InInstallRoot $backupDir) -Recurse -Force -ErrorAction Stop
    }
} finally {
    if ($stagingRoot -and (Test-PathEntry $stagingRoot)) {
        Remove-Item -LiteralPath (Assert-InInstallRoot $stagingRoot) -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($null -ne $lockHandle) { $lockHandle.Dispose() }
    if ($lockOwned -and [System.IO.File]::Exists($lockPath)) { [System.IO.File]::Delete($lockPath) }
}

Write-Host "Installed $skillName to: $destDir ($installKind, scope=$scope)"
Write-Host "Restart or re-run Codex, Claude Code, or Gemini to pick up the new skill."
