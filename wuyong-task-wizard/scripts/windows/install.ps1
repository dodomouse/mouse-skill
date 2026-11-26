$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$repositoryRoot = Split-Path -Parent $skillDir
$skillName = Split-Path -Leaf $skillDir
$scope = "user"
$mode = "link"

function Show-Usage {
    Write-Host "Usage: install.ps1 [--scope user|codex-home|claude-home|gemini-home|repo] [--link|--copy]"
    Write-Host "Default scope is user, which installs to `$env:AISKILL_SKILLS_ROOT or `$HOME\.agents\skills."
    Write-Host "Use --scope codex-home, claude-home, or gemini-home only when a profile-local install is intentional."
    Write-Host "On Windows, --link installs Wizard via symlink, junction, or verified copy fallback."
    Write-Host "The Archify compatibility entry only verifies the Provider Hub managed runtime; it does not install Archify separately."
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
        $candidate = Get-Command $commandName -ErrorAction SilentlyContinue
        if (-not $candidate) {
            continue
        }
        try {
            $null = & $candidate.Source -c "import sys; raise SystemExit(0 if sys.version_info.major >= 3 else 1)" 2>$null
            if ($LASTEXITCODE -eq 0) {
                return [pscustomobject]@{
                    Source = $candidate.Source
                    PrefixArgs = @()
                    DisplayName = $commandName
                }
            }
        } catch {
        }
    }

    throw "Python 3 is required to verify the Provider Hub managed Archify runtime. Tried: py -3, python3, python."
}

function Assert-WizardRoutingRuntimeSynchronized {
    $syncer = Join-Path (Join-Path $repositoryRoot "scripts") "sync_wizard_routing_runtime.py.source"
    if (-not (Test-Path -LiteralPath $syncer -PathType Leaf)) {
        throw "Missing Wizard routing runtime synchronization command: $syncer"
    }
    $python = Resolve-Python3Command
    $commandArguments = @()
    $commandArguments += $python.PrefixArgs
    $commandArguments += @("-X", "utf8", "-B", $syncer, "--check", "--format", "json")
    & $python.Source @commandArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Wizard routing runtime synchronization check failed with exit code $LASTEXITCODE ($($python.DisplayName))."
    }
}

function Assert-ProtectedHealthcheckRuntimeSynchronized {
    $syncer = Join-Path (Join-Path $repositoryRoot "scripts") "sync_protected_healthcheck_runtime.py.source"
    if (-not (Test-Path -LiteralPath $syncer -PathType Leaf)) {
        throw "Missing protected healthcheck runtime synchronization command: $syncer"
    }
    $python = Resolve-Python3Command
    $commandArguments = @()
    $commandArguments += $python.PrefixArgs
    $commandArguments += @("-X", "utf8", "-B", $syncer, "--check", "--format", "json")
    & $python.Source @commandArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Protected healthcheck runtime synchronization check failed with exit code $LASTEXITCODE ($($python.DisplayName))."
    }
}

Assert-WizardRoutingRuntimeSynchronized
Assert-ProtectedHealthcheckRuntimeSynchronized
[System.IO.Directory]::CreateDirectory($destRoot) | Out-Null

function Install-ArchifyCompanion {
    if ($env:WUYONG_SKIP_EXTERNAL_DEPENDENCIES -eq "1") {
        return
    }
    $installer = Join-Path (Join-Path $skillDir "scripts") "install_archify_companion.py"
    $source = Join-Path (Join-Path $repositoryRoot "3rd-project") "archify"
    $manifest = Join-Path (Join-Path $repositoryRoot "3rd-project") "archify.upstream.json"
    $arguments = @($installer, "--skills-root", $destRoot, "--source", $source, "--manifest", $manifest, "--mode", $mode)
    $python = Resolve-Python3Command
    $designInstaller = Join-Path $skillDir "internal-modules/wuyong-diagram-designer/scripts/diagram_design_resources.py"
    $designArguments = @($python.PrefixArgs) + @($designInstaller, "--skills-root", $destRoot, "--mode", "ensure")
    & $python.Source @designArguments
    if ($LASTEXITCODE -ne 0) { throw "diagram-design resource installation failed ($LASTEXITCODE)." }
    $commandArguments = @()
    $commandArguments += $python.PrefixArgs
    $commandArguments += $arguments
    & $python.Source @commandArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Provider Hub managed Archify compatibility check failed with exit code $LASTEXITCODE ($($python.DisplayName))."
    }
}

Install-ArchifyCompanion

if (Test-Path -LiteralPath $destDir) {
    try {
        $existing = (Resolve-Path -LiteralPath $destDir).Path
        $source = (Resolve-Path -LiteralPath $skillDir).Path
        if ($existing -eq $source) {
            $item = Get-Item -LiteralPath $destDir -Force
            $isReparsePoint = (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0)
            if (($mode -eq "link") -or (-not $isReparsePoint)) {
                Write-Host "$skillName is already installed at: $destDir"
                exit 0
            }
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
Write-Host "Restart or re-run Codex, Claude Code, or Gemini to pick up the new skill."
