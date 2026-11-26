$ErrorActionPreference = "Stop"

if (($args -contains "--help") -or ($args -contains "-h")) {
  Write-Host "用法：install.bat [--scope user|codex-home|claude-home|gemini-home|repo] [--link|--copy] [选项]"
  Write-Host "也可使用 PowerShell 直接运行 install.ps1，参数相同。"
  Write-Host "默认安装到用户技能目录，必需软件由现有固定版本的 Provider（第三方能力组件）安装流程处理。"
  Write-Host "--scope user          使用 AISKILL_SKILLS_ROOT 或用户的 .agents/skills 目录（默认）。"
  Write-Host "--scope codex-home    使用 CODEX_HOME/skills 或用户的 .codex/skills 目录。"
  Write-Host "--scope claude-home   使用 CLAUDE_CONFIG_DIR/skills 或用户的 .claude/skills 目录。"
  Write-Host "--scope gemini-home   使用 GEMINI_CLI_HOME/skills 或用户的 .gemini/skills 目录。"
  Write-Host "--scope repo          仅显示当前仓库的使用说明，不执行安装。"
  Write-Host "--link | --copy       链接安装（默认）或复制安装。"
  Write-Host "--check-external-dependencies    只检查技能和必需软件。"
  Write-Host "--plan-external-dependencies     只显示安装计划，不执行安装。"
  Write-Host "--offline-cache <目录>           从已有离线缓存安装。"
  exit 0
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$installScope = "user"
$externalDependencyMode = "ensure"
for ($i = 0; $i -lt $args.Count; $i++) {
  $arg = [string]$args[$i]
  if (($arg -eq "--scope") -or ($arg -eq "-Scope")) {
    if (($i + 1) -ge $args.Count) { throw "--scope requires user, codex-home, claude-home, gemini-home, or repo." }
    $installScope = [string]$args[$i + 1]
    $i++
  } elseif ($arg -eq "--check-external-dependencies") {
    $externalDependencyMode = "check"
  } elseif (($arg -eq "--plan-external-dependencies") -or ($arg -eq "--dry-run-external-dependencies")) {
    $externalDependencyMode = "plan"
  }
}

if ($installScope -notin @("user", "codex-home", "claude-home", "gemini-home", "repo")) {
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

$target = Join-Path (Join-Path (Join-Path $scriptDir "platform") "windows") "install.ps1"
if (-not (Test-Path $target)) { throw "Missing Windows platform installer: $target" }
& $target @args
