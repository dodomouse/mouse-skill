$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Resolve-Path (Join-Path $scriptDir "..\..")

function Invoke-Python3 {
  $pythonLauncher = Get-Command py -ErrorAction SilentlyContinue
  if ($pythonLauncher) {
    $pyCanRun = $false
    try {
      $null = & $pythonLauncher.Source -3 -c "import sys; raise SystemExit(0 if sys.version_info.major >= 3 else 1)" 2>&1
      $pyCanRun = ($LASTEXITCODE -eq 0)
    } catch {
      $pyCanRun = $false
    }
    if ($pyCanRun) {
      & $pythonLauncher.Source -3 @args
      if ($LASTEXITCODE -ne 0) { throw "Python command failed with exit code $LASTEXITCODE" }
      return
    }
  }

  $python = Get-Command python -ErrorAction SilentlyContinue
  if ($python) {
    & $python.Source -c "import sys; raise SystemExit(0 if sys.version_info.major >= 3 else 1)" | Out-Null
    if ($LASTEXITCODE -eq 0) {
      & $python.Source @args
      if ($LASTEXITCODE -ne 0) { throw "Python command failed with exit code $LASTEXITCODE" }
      return
    }
  }

  throw "Python 3 launcher not found; install Python or ensure py/python is on PATH"
}

foreach ($relative in @("SKILL.md", "VERSION", "README.md", "references\routing-matrix.md", "references\internal-skill-coverage.md", "templates\task-wizard-output-template.md", "scripts\install.sh", "scripts\self-test.sh")) {
  if (-not (Test-Path (Join-Path $skillDir $relative))) { throw "Missing $relative" }
}

$skill = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "SKILL.md")
$template = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "templates\task-wizard-output-template.md")
$routing = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "references\routing-matrix.md")
$coverage = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "references\internal-skill-coverage.md")

foreach ($needle in @("public_menu_count: 0", "selected_route_source", "not_applicable_menu_removed", "explicit optional gate", "default_method_provider: native-codex", "Direct Execution", "Managed Workflow", "healthcheck-slice", "bugfix-slice", "readonly-analysis-slice", "vertical-slice", "playdown-plan-slice", "takeover-readonly-slice", "native-primary")) {
  if (-not (($skill + "`n" + $routing).Contains($needle))) { throw "Missing $needle" }
}
foreach ($needle in @("结果", "主要修改", "Verification Gate", "验证结果", "剩余风险（仅存在时）")) {
  if (-not $template.Contains($needle)) { throw "Missing template $needle" }
}
$removedProjectMarker = "7. " + "创建 agent " + "友好的新项目"
$removedPublishMarker = "8. " + "提交并 push " + "当前工程与知识库"
$removedEightMenuMarker = "主菜单固定为 " + "8 " + "项"
foreach ($needle in @($removedProjectMarker, $removedPublishMarker, $removedEightMenuMarker)) {
  if ($skill.Contains($needle)) { throw "Forbidden menu marker remains $needle" }
}
if (-not $coverage.Contains("wuyong-slice-contract")) { throw "Missing wuyong-slice-contract coverage" }

Invoke-Python3 (Join-Path $skillDir "internal-modules\wuyong-external-capability-adapter\scripts\self-test.py") | Out-Null

Write-Output "wuyong-task-wizard self-test passed."
