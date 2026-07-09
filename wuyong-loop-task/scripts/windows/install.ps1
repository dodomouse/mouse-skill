$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$skillName = Split-Path -Leaf $skillDir
$scope = "user"
$mode = "link"

function Show-Usage {
    Write-Host "Usage: install.ps1 [--scope user|codex-home|repo] [--link|--copy]"
    Write-Host "Default scope is user, which installs to `$env:AISKILL_SKILLS_ROOT or `$HOME\.agents\skills."
    Write-Host "Use --scope codex-home only when a profile-local install is intentional."
    Write-Host "On Windows, --link tries a directory symlink first, then a junction, then copy fallback."
    Write-Host "Use --scope repo to print repo-local guidance without writing into this repository."
}

for ($i = 0; $i -lt $args.Count; $i++) {
    $arg = [string]$args[$i]
    if ($arg -eq "--scope") {
        $i++
        if ($i -ge $args.Count) { throw "--scope requires user, codex-home, or repo" }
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

if ($scope -eq "user") {
    $destRoot = User-Skills-Root
} elseif ($scope -eq "codex-home") {
    $destRoot = Codex-Home-Skills-Root
} elseif ($scope -eq "repo") {
    Write-Host "Repo-scope install is intentionally not automatic."
    Write-Host "To use repo-local skills, point Codex/agent tooling at: $skillDir"
    Write-Host "To install user-scope: `$env:AISKILL_SKILLS_ROOT = (Join-Path (Join-Path `$HOME '.agents') 'skills'); & '$scriptDir\install.ps1' --scope user"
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

function Write-ManagedMarker {
    if ($installKind -like "copy*") {
        $marker = @{
            schema_version = "1.0"
            repository = "dodomouse/aiskill"
            skill_name = $skillName
            install_kind = $installKind
            source_path = $skillDir
        } | ConvertTo-Json -Compress
        Set-Content -LiteralPath (Join-Path $destDir ".aiskill-managed.json") -Value $marker -Encoding UTF8
    }
}

function Copy-Install {
    Copy-Item -LiteralPath $skillDir -Destination $destDir -Recurse
    Get-ChildItem -LiteralPath $destDir -Recurse -Force -Directory | Where-Object { $_.Name -in @("__pycache__", ".pytest_cache", "_artifacts") } | Remove-Item -Recurse -Force
    Get-ChildItem -LiteralPath $destDir -Recurse -Force -File -Filter ".DS_Store" | Remove-Item -Force
}

function Link-Install {
    try {
        New-Item -ItemType SymbolicLink -Path $destDir -Target $skillDir -ErrorAction Stop | Out-Null
        return "symlink"
    } catch {
        Write-Warning "Symlink failed for $skillName; trying junction link."
    }

    try {
        New-Item -ItemType Junction -Path $destDir -Target $skillDir -ErrorAction Stop | Out-Null
        return "junction"
    } catch {
        Write-Warning "Junction link failed for $skillName; falling back to copy."
    }

    Copy-Install
    return "copy-fallback"
}

$installKind = "symlink"
if ($mode -eq "copy") {
    Copy-Install
    $installKind = "copy"
} else {
    $installKind = Link-Install
}

Write-ManagedMarker

Write-Host "Installed $skillName to: $destDir ($installKind, scope=$scope)"
Write-Host "Restart or re-run Codex to pick up the new skill."
