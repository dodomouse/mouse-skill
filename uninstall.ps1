$ErrorActionPreference = "Stop"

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

  throw "卸载需要 Python 3。已尝试：py -3、python3、python。"
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$target = Join-Path (Join-Path $scriptDir "scripts") "uninstall.py"
if (-not (Test-Path -LiteralPath $target -PathType Leaf)) {
  throw "缺少共用卸载脚本：$target"
}
$python = Resolve-Python3Command
$commandArguments = @()
$commandArguments += $python.PrefixArgs
$commandArguments += @("-X", "utf8", "-B", $target)
$commandArguments += $args
& $python.Source @commandArguments
exit $LASTEXITCODE
