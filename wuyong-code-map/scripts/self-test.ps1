$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent $scriptDir
$repoDir = Split-Path -Parent $skillDir
$failures = New-Object System.Collections.Generic.List[string]
$oldStage = "source" + "-map"
$oldSkill = "wuyong-" + $oldStage

function Add-Failure {
    param([string]$Message)
    $failures.Add($Message) | Out-Null
}

function Require-File {
    param([string]$Relative)
    if (-not (Test-Path -LiteralPath (Join-Path $skillDir $Relative) -PathType Leaf)) {
        Add-Failure "missing file: $Relative"
    }
}

function Require-Directory {
    param([string]$Relative)
    if (-not (Test-Path -LiteralPath (Join-Path $skillDir $Relative) -PathType Container)) {
        Add-Failure "missing directory: $Relative"
    }
}

function Decode-Utf8Path {
    param([string]$Value)
    return [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($Value))
}

Require-File "SKILL.md"
Require-File "VERSION"
Require-File "README.md"
Require-File "skill.capability.json"
Require-File "scripts/code_map.py"
Require-File "scripts/project_scan_plan.py"
Require-File "scripts/project_scan_result.py"
Require-File "scripts/extract_structure.py"
Require-File "scripts/diff_node_candidates.py"
Require-File "scripts/static_graph_builder.py"
Require-File "scripts/graph_review.py"
Require-File "scripts/code_map_update.py"
Require-File "scripts/code_map_freshness_gate.py"
Require-File "scripts/diff_overlay.py"
Require-File "scripts/export_explorer_data.py"
Require-File "scripts/export_dashboard_html.py"
Require-File "scripts/guided_tour.py"
Require-File "scripts/build_share_pack.py"
Require-File "scripts/foundation.py"
Require-File "scripts/unified_graph_adapter.py"
Require-File "scripts/python_ast_graph_extractor.py"
Require-File "scripts/unified_graph_selftest.py"
Require-File "scripts/external_graph_provider_intake.py"
Require-File "scripts/external_graph_provider_intake_selftest.py"
Require-File "scripts/frontend_source_map_validate.py"
Require-File "scripts/frontend_source_map_selftest.py"
Require-File "templates/frontend-source-map.schema.json"
Require-Directory "references"
Require-Directory "templates"
Require-Directory "selftests"

if (-not (Test-Path -LiteralPath (Join-Path $repoDir "scripts/run_code_map_selftest.py") -PathType Leaf)) {
    Add-Failure "missing file: scripts/run_code_map_selftest.py"
}
if (-not (Test-Path -LiteralPath (Join-Path $repoDir "scripts/run_code_map_project_scan_plan_selftest.py") -PathType Leaf)) {
    Add-Failure "missing file: scripts/run_code_map_project_scan_plan_selftest.py"
}
if (-not (Test-Path -LiteralPath (Join-Path $repoDir "scripts/run_code_map_project_scan_result_selftest.py") -PathType Leaf)) {
    Add-Failure "missing file: scripts/run_code_map_project_scan_result_selftest.py"
}
if (-not (Test-Path -LiteralPath (Join-Path $repoDir "scripts/run_code_map_static_graph_builder_selftest.py") -PathType Leaf)) {
    Add-Failure "missing file: scripts/run_code_map_static_graph_builder_selftest.py"
}
if (-not (Test-Path -LiteralPath (Join-Path $repoDir "scripts/run_code_map_review_update_diff_selftest.py") -PathType Leaf)) {
    Add-Failure "missing file: scripts/run_code_map_review_update_diff_selftest.py"
}
if (-not (Test-Path -LiteralPath (Join-Path $repoDir "scripts/run_code_map_full_flow_selftest.py") -PathType Leaf)) {
    Add-Failure "missing file: scripts/run_code_map_full_flow_selftest.py"
}

@(
    "cmVmZXJlbmNlcy/ku6PnoIHlnLDlm77mgLvkvZPmnrbmnoQubWQ=",
    "cmVmZXJlbmNlcy/lm77osLHmqKHlnosubWQ=",
    "cmVmZXJlbmNlcy/miavmj4/pmLbmrrUubWQ=",
    "cmVmZXJlbmNlcy/nva7kv6HluqbkuI7or4Hmja7op4TliJkubWQ=",
    "cmVmZXJlbmNlcy/ku6PnoIHor4TlrqHpm4bmiJAubWQ=",
    "cmVmZXJlbmNlcy/kuJrliqHooYzkuLrmmKDlsIQubWQ=",
    "cmVmZXJlbmNlcy/mnrbmnoTor4TlrqHop4TliJkubWQ=",
    "cmVmZXJlbmNlcy/pobnnm67nlLvlg48ubWQ=",
    "cmVmZXJlbmNlcy/ku47mupDnoIHlnLDlm77ov4Hnp7vliLDku6PnoIHlnLDlm74ubWQ=",
    "cmVmZXJlbmNlcy/pobnnm67ku6PnoIHlnLDlm77lrp7kvovljY/orq4ubWQ="
) | ForEach-Object { Require-File (Decode-Utf8Path $_) }
Require-File "references/外部图谱工具no-vendor摄取.md"
Require-File "references/静态探索导出与分享包.md"
Require-File "references/有界查询与上下文切片.md"

@(
    "dGVtcGxhdGVzL+S7o+eggeWcsOWbvumFjee9ruaooeadvy55YW1s",
    "dGVtcGxhdGVzL+mhueebrueUu+WDj+aooeadvy55YW1s",
    "dGVtcGxhdGVzL+iKgueCueaooeWei+ekuuS+iy5qc29u",
    "dGVtcGxhdGVzL+i+ueaooeWei+ekuuS+iy5qc29u",
    "dGVtcGxhdGVzL+W9seWTjeafpeivouaKpeWRiuaooeadvy5tZA==",
    "dGVtcGxhdGVzL+S4muWKoeihjOS4uuWcsOWbvuaooeadvy5tZA==",
    "dGVtcGxhdGVzL+aetuaehOivhOWuoeaooeadvy5tZA==",
    "dGVtcGxhdGVzL+S7o+eggeivhOWuoeWcsOWbvuafpeivouaooeadvy5tZA==",
    "dGVtcGxhdGVzL+mhueebruS7o+eggeWcsOWbvuaOiOadg+aooeadvy55YW1s",
    "dGVtcGxhdGVzL+WPquivu+aJq+aPj+iuoeWIkuaooeadvy5tZA==",
    "dGVtcGxhdGVzL2RpZmboioLngrnlgJnpgInmmKDlsITmqKHmnb8ubWQ="
) | ForEach-Object { Require-File (Decode-Utf8Path $_) }
Require-File "templates/.code-mapignore模板"
Require-File "templates/no-vendor摄取模板.md"
Require-File "templates/explorer数据导出模板.json"
Require-File "templates/dashboard静态导出模板.md"
Require-File "templates/guided-tour模板.md"
Require-File "templates/share-pack清单模板.md"
Require-File "templates/share-pack.gitignore模板"
Require-File "templates/external-graph-provider-intake.schema.json"

try {
    $jsonPath = Join-Path $skillDir (Decode-Utf8Path "c2VsZnRlc3RzL+WQiOaIkOS7o+eggeWcsOWbvuekuuS+iy5qc29u")
    $null = Get-Content -Raw -Encoding UTF8 -LiteralPath $jsonPath | ConvertFrom-Json
} catch {
    Add-Failure "invalid JSON: selftests/合成代码地图示例.json"
}

$python = Get-Command py -ErrorAction SilentlyContinue
$pythonPrefix = @("-3")
if (-not $python) {
    $python = Get-Command python -ErrorAction SilentlyContinue
    $pythonPrefix = @()
}
if (-not $python) {
    $python = Get-Command python3 -ErrorAction SilentlyContinue
    $pythonPrefix = @()
}
if ($python) {
    $jsonPath = Join-Path $skillDir (Decode-Utf8Path "c2VsZnRlc3RzL+WQiOaIkOS7o+eggeWcsOWbvuekuuS+iy5qc29u")
    $codeMapPath = Join-Path $skillDir "scripts/code_map.py"
    $rootSelftest = Join-Path $repoDir "scripts/run_code_map_selftest.py"
    $rootProjectSelftest = Join-Path $repoDir "scripts/run_code_map_project_scan_plan_selftest.py"
    $rootProjectScanResultSelftest = Join-Path $repoDir "scripts/run_code_map_project_scan_result_selftest.py"
    $rootStaticGraphSelftest = Join-Path $repoDir "scripts/run_code_map_static_graph_builder_selftest.py"
    $rootReviewUpdateDiffSelftest = Join-Path $repoDir "scripts/run_code_map_review_update_diff_selftest.py"
    $rootFullFlowSelftest = Join-Path $repoDir "scripts/run_code_map_full_flow_selftest.py"
    $frontendSourceSelftest = Join-Path $skillDir "scripts/frontend_source_map_selftest.py"
    $unifiedGraphSelftest = Join-Path $skillDir "scripts/unified_graph_selftest.py"
    $externalGraphProviderSelftest = Join-Path $skillDir "scripts/external_graph_provider_intake_selftest.py"
    & $python.Source @pythonPrefix $codeMapPath validate --input $jsonPath --format json | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Add-Failure "code_map.py validate failed"
    }
    & $python.Source @pythonPrefix $rootSelftest | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Add-Failure "scripts/run_code_map_selftest.py failed"
    }
    & $python.Source @pythonPrefix $rootProjectSelftest | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Add-Failure "scripts/run_code_map_project_scan_plan_selftest.py failed"
    }
    & $python.Source @pythonPrefix $rootProjectScanResultSelftest | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Add-Failure "scripts/run_code_map_project_scan_result_selftest.py failed"
    }
    & $python.Source @pythonPrefix $rootStaticGraphSelftest | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Add-Failure "scripts/run_code_map_static_graph_builder_selftest.py failed"
    }
    & $python.Source @pythonPrefix $rootReviewUpdateDiffSelftest | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Add-Failure "scripts/run_code_map_review_update_diff_selftest.py failed"
    }
    & $python.Source @pythonPrefix $rootFullFlowSelftest | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Add-Failure "scripts/run_code_map_full_flow_selftest.py failed"
    }
    & $python.Source @pythonPrefix $frontendSourceSelftest | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Add-Failure "frontend_source_map_selftest.py failed"
    }
    & $python.Source @pythonPrefix $unifiedGraphSelftest | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Add-Failure "unified_graph_selftest.py failed"
    }
    & $python.Source @pythonPrefix $externalGraphProviderSelftest | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Add-Failure "external_graph_provider_intake_selftest.py failed"
    }
} else {
    Add-Failure "python3 or python is required for code-map validation"
}

if (Test-Path -LiteralPath (Join-Path $repoDir $oldSkill) -PathType Container) {
    Add-Failure "$oldSkill directory still exists"
}

$versions = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $repoDir "wuyong-skill-versions.md")
if ($versions.Contains('"name": "' + $oldSkill + '"') -or $versions.Contains('"path": "' + $oldSkill + '"')) {
    Add-Failure "wuyong-skill-versions.md still registers $oldSkill"
}

$rg = Get-Command rg -ErrorAction SilentlyContinue
if ($rg) {
    Push-Location -LiteralPath $repoDir
    try {
        $migrationLeaf = Split-Path -Leaf (Decode-Utf8Path "cmVmZXJlbmNlcy/ku47mupDnoIHlnLDlm77ov4Hnp7vliLDku6PnoIHlnLDlm74ubWQ=")
        $migrationPath = "wuyong-code-map/references/" + $migrationLeaf
        $refs = & $rg.Source -n $oldSkill . `
            --glob "!codex_context/**" `
            --glob "!wuyong-code-map/README.md" `
            --glob "!wuyong-code-map/SKILL.md" `
            --glob "!$migrationPath" `
            --glob "!wuyong-code-map/scripts/self-test.sh" `
            --glob "!wuyong-code-map/scripts/self-test.ps1" `
            --glob "!.git/**" 2>$null
        if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne 1) {
            Add-Failure "rg failed while checking references"
        } elseif ($refs) {
            Add-Failure ("active $oldSkill references remain: " + ($refs -join "; "))
        }
    } finally {
        Pop-Location
    }
} else {
    Add-Failure "rg is required for reference validation"
}

if ($failures.Count -gt 0) {
    Write-Host "fail"
    foreach ($failure in $failures) {
        Write-Host "- $failure"
    }
    exit 1
}

Write-Host "pass"
