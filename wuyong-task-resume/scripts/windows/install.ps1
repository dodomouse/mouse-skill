$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$skillName = Split-Path -Leaf $skillDir
$scope = "user"
$mode = "link"

function Show-Usage {
    Write-Host "Usage: install.ps1 [--scope user|codex-home|claude-home|gemini-home|repo] [--link|--copy]"
    Write-Host "Install wuyong-task-wizard beside this alias so the canonical snapshot tool is available."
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
    Write-Host "Point Codex, Claude Code, or Gemini at: $skillDir"
    exit 0
} else {
    throw "Unsupported --scope: $scope"
}

$destDir = Join-Path $destRoot $skillName
[System.IO.Directory]::CreateDirectory($destRoot) | Out-Null

if (Test-Path -LiteralPath $destDir) {
    try {
        $existing = (Resolve-Path -LiteralPath $destDir).Path
        $source = (Resolve-Path -LiteralPath $skillDir).Path
        if ($existing -eq $source) {
            Write-Host "$skillName is already installed at: $destDir"
            exit 0
        }
    } catch {
    }
    Remove-Item -LiteralPath $destDir -Recurse -Force
    Write-Host "Uninstalled previous $skillName install at: $destDir"
}

function Copy-Install {
    Copy-Item -LiteralPath $skillDir -Destination $destDir -Recurse
    Get-ChildItem -LiteralPath $destDir -Recurse -Force -Directory |
        Where-Object { $_.Name -in @("__pycache__", ".pytest_cache", "_artifacts") } |
        Remove-Item -Recurse -Force
    Get-ChildItem -LiteralPath $destDir -Recurse -Force -File -Filter ".DS_Store" |
        Remove-Item -Force
}

function Link-Install {
    try {
        New-Item -ItemType SymbolicLink -Path $destDir -Target $skillDir -ErrorAction Stop | Out-Null
        return "symlink"
    } catch {
        Write-Warning "Symlink failed; trying junction."
    }
    try {
        New-Item -ItemType Junction -Path $destDir -Target $skillDir -ErrorAction Stop | Out-Null
        return "junction"
    } catch {
        Write-Warning "Junction failed; falling back to copy."
    }
    Copy-Install
    return "copy-fallback"
}

if ($mode -eq "copy") {
    Copy-Install
    $installKind = "copy"
} else {
    $installKind = Link-Install
}

Write-Host "Installed $skillName to: $destDir ($installKind, scope=$scope)"
Write-Host "Ensure wuyong-task-wizard is installed beside it, then restart Codex, Claude Code, or Gemini."
