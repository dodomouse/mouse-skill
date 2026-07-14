$ErrorActionPreference = "Stop"

$tmpRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("wuyong-optimize-test-" + [System.Guid]::NewGuid().ToString("N"))
$projectRoot = Join-Path $tmpRoot "sample-project"
New-Item -ItemType Directory -Path (Join-Path $projectRoot "src\auth") -Force | Out-Null
Set-Content -LiteralPath (Join-Path $projectRoot "README.md") -Value "# Sample Project" -Encoding UTF8

function Run-OptimizeTest {
    param(
        [Parameter(ValueFromRemainingArguments = $true)]
        [string[]] $ArgsList
    )
    $environmentName = "WUYONG_OPTIMIZE_TEST_ARGS"
    $previousValue = [Environment]::GetEnvironmentVariable($environmentName, "Process")
    try {
        [Environment]::SetEnvironmentVariable(
            $environmentName,
            (ConvertTo-Json -InputObject @($ArgsList) -Compress),
            "Process"
        )
        & py -3 -c "import json,os,runpy,sys;sys.argv=['optimize_test.py',*json.loads(os.environ['WUYONG_OPTIMIZE_TEST_ARGS'])];runpy.run_path('wuyong-optimize-test/scripts/optimize_test.py',run_name='__main__')"
    } finally {
        if ($null -eq $previousValue) {
            [Environment]::SetEnvironmentVariable($environmentName, $null, "Process")
        } else {
            [Environment]::SetEnvironmentVariable($environmentName, $previousValue, "Process")
        }
    }
}

try {
    Run-OptimizeTest init --implementation-root $projectRoot --project-slug sample-project --initialize-test-root --policy-decision allow --slice-type test-complement --format json |
        Set-Content -LiteralPath (Join-Path $tmpRoot "init.json") -Encoding UTF8

    if (-not (Test-Path -LiteralPath (Join-Path $projectRoot "test"))) { throw "missing test root" }
    if (-not (Test-Path -LiteralPath (Join-Path $projectRoot "test\README.md"))) { throw "missing test README" }
    if (-not (Test-Path -LiteralPath (Join-Path $projectRoot "test\test-manifest.json"))) { throw "missing test manifest" }

    Run-OptimizeTest check --implementation-root $projectRoot --changed-files-json '["src/auth/login.py"]' --test-files-json '[]' --format json > (Join-Path $tmpRoot "missing-test.json")
    if ($LASTEXITCODE -eq 0) { throw "behavior code change without test unexpectedly passed" }
    $missingTest = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "missing-test.json") | ConvertFrom-Json
    if ($missingTest.status -ne "fail") { throw "expected missing test failure" }
    if (-not $missingTest.behavior_change_detected) { throw "expected behavior change" }
    if ($missingTest.changed_code_files[0] -ne "src/auth/login.py") { throw "unexpected changed code file" }
    if ($missingTest.actual_test_updates.Count -ne 0) { throw "unexpected test updates" }
    if ($missingTest.gaps -notcontains "missing_test_cochange") { throw "missing test cochange gap" }

    Run-OptimizeTest check --implementation-root $projectRoot --changed-files-json '["src/auth/login.py"]' --test-files-json '["test/unit/login_test.py"]' --test-mapping-json '[{"source_file":"src/auth/login.py","test_files":["test/unit/login_test.py"],"case_type":"regression","acceptance":["negative invalid login is rejected"]}]' --format json |
        Set-Content -LiteralPath (Join-Path $tmpRoot "with-test.json") -Encoding UTF8
    $withTest = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "with-test.json") | ConvertFrom-Json
    if ($withTest.status -ne "cochange_present") { throw "expected cochange_present" }
    if ($withTest.status -eq "pass") { throw "check without evidence must not pass" }
    if ($withTest.verification_status -ne "needs_verification") { throw "expected needs_verification" }
    if ($withTest.source_test_mappings[0].source_file -ne "src/auth/login.py") { throw "unexpected source mapping" }

    Run-OptimizeTest check --implementation-root $projectRoot --changed-files-json '["src/auth/login.py"]' --test-files-json '["test\\unit\\login_test.py"]' --test-mapping-json '[{"source_file":"src/auth/login.py","test_files":["test/unit/login_test.py"],"case_type":"regression","acceptance":["negative invalid login is rejected"]}]' --format json |
        Set-Content -LiteralPath (Join-Path $tmpRoot "windows-path.json") -Encoding UTF8
    $windowsPath = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "windows-path.json") | ConvertFrom-Json
    if ($windowsPath.actual_test_updates[0] -ne "test/unit/login_test.py") { throw "Windows path was not normalized" }

    Run-OptimizeTest check --implementation-root $projectRoot --changed-files-json '["src/user.py"]' --test-files-json '["test/unit/superuser_test.py"]' --format json |
        Set-Content -LiteralPath (Join-Path $tmpRoot "heuristic-mapping.json") -Encoding UTF8
    $heuristicMapping = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "heuristic-mapping.json") | ConvertFrom-Json
    if ($heuristicMapping.status -ne "conditional-pending") { throw "expected heuristic conditional-pending" }
    if ($heuristicMapping.gaps -notcontains "heuristic_mapping_requires_confirmation") { throw "missing heuristic confirmation gap" }
    if (-not $heuristicMapping.mapping_confirmation_required) { throw "expected mapping confirmation required" }

    Run-OptimizeTest check --implementation-root $projectRoot --changed-files-json '["src/payments/charge.py"]' --test-files-json '[]' --test-mapping-json '[{"source_file":"src/payments/charge.py","test_files":["test/unit/charge_test.py"],"case_type":"regression"}]' --format json > (Join-Path $tmpRoot "explicit-mapping-missing-actual.json")
    if ($LASTEXITCODE -eq 0) { throw "explicit mapping created a non-actual test update" }
    $explicitMappingMissingActual = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "explicit-mapping-missing-actual.json") | ConvertFrom-Json
    if ($explicitMappingMissingActual.status -ne "fail") { throw "expected explicit mapping missing actual failure" }
    if ($explicitMappingMissingActual.actual_test_updates.Count -ne 0) { throw "mapping must not create actual test updates" }
    if ($explicitMappingMissingActual.mapped_tests_not_in_actual_test_updates[0] -ne "test/unit/charge_test.py") { throw "missing mapped test not actual path" }
    if ($explicitMappingMissingActual.gaps -notcontains "mapped_test_not_in_actual_test_updates") { throw "missing mapped-test-not-actual gap" }
    if ($explicitMappingMissingActual.gaps -notcontains "missing_test_cochange") { throw "missing test cochange gap for fake mapping" }

    Run-OptimizeTest check --implementation-root $projectRoot --changed-files-json '["src/payments/charge.py"]' --test-files-json '["test/unit/charge_test.py"]' --test-mapping-json '[{"source_file":"src/payments/charge.py","test_files":["test/unit/charge_test.py"],"case_type":"regression"}]' --format json |
        Set-Content -LiteralPath (Join-Path $tmpRoot "explicit-mapping.json") -Encoding UTF8
    $explicitMapping = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "explicit-mapping.json") | ConvertFrom-Json
    if ($explicitMapping.status -ne "cochange_present") { throw "explicit mapping did not satisfy cochange" }
    if ($explicitMapping.actual_test_updates[0] -ne "test/unit/charge_test.py") { throw "explicit mapping test update missing" }
    if ($explicitMapping.source_test_mappings[0].mapping_source -ne "explicit") { throw "unexpected explicit mapping source" }
    if ($explicitMapping.missing_source_mappings.Count -ne 0) { throw "explicit mapping should have no missing sources" }

    Run-OptimizeTest check --implementation-root $projectRoot --changed-files-json '["src/a.py", "src/b.py", "src/c.py"]' --test-files-json '["test/unit/a_test.py"]' --format json > (Join-Path $tmpRoot "missing-source-mapping.json")
    if ($LASTEXITCODE -eq 0) { throw "multiple behavior files with only one mapped test unexpectedly passed" }
    $missingMapping = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "missing-source-mapping.json") | ConvertFrom-Json
    if ($missingMapping.status -ne "fail") { throw "expected missing mapping failure" }
    if ($missingMapping.gaps -notcontains "missing_source_test_mapping") { throw "missing source mapping gap" }
    if (($missingMapping.missing_source_mappings -join ",") -ne "src/b.py,src/c.py") { throw "unexpected missing source mappings" }

    Run-OptimizeTest check --implementation-root $projectRoot --changed-files-json '["src/auth/login.py", "package.json"]' --test-files-json '["test/unit/login_test.py"]' --test-mapping-json '[{"source_file":"src/auth/login.py","test_files":["test/unit/login_test.py"],"case_type":"regression","acceptance":["negative invalid login is rejected"]}]' --format json |
        Set-Content -LiteralPath (Join-Path $tmpRoot "needs-classification.json") -Encoding UTF8
    $needsClassification = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "needs-classification.json") | ConvertFrom-Json
    if ($needsClassification.status -ne "conditional-pending") { throw "expected conditional-pending" }
    if ($needsClassification.needs_classification[0] -ne "package.json") { throw "unexpected needs_classification" }
    if ($needsClassification.gaps -notcontains "needs_classification") { throw "missing classification gap" }

    New-Item -ItemType Directory -Path (Join-Path $projectRoot "test\unit") -Force | Out-Null
    Set-Content -LiteralPath (Join-Path $projectRoot "test\unit\login_test.py") -Value "def test_login_contract():`n    assert True" -Encoding UTF8

    Run-OptimizeTest check --implementation-root $projectRoot --changed-files-json '["src/auth/login.py", "package.json"]' --test-files-json '["test/unit/login_test.py"]' --test-mapping-json '[{"source_file":"src/auth/login.py","test_files":["test/unit/login_test.py"],"case_type":"regression","acceptance":["negative invalid login is rejected"]}]' --strict --format json > (Join-Path $tmpRoot "needs-classification-strict.json")
    if ($LASTEXITCODE -eq 0) { throw "conditional-pending unexpectedly passed in strict mode" }
    $needsClassificationStrict = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "needs-classification-strict.json") | ConvertFrom-Json
    if ($needsClassificationStrict.status -ne "conditional-pending") { throw "expected strict conditional-pending" }

    Run-OptimizeTest check --implementation-root $projectRoot --changed-files-json '["README.md", "docs/usage.md"]' --test-files-json '[]' --format json |
        Set-Content -LiteralPath (Join-Path $tmpRoot "docs-only.json") -Encoding UTF8
    $docsOnly = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "docs-only.json") | ConvertFrom-Json
    if ($docsOnly.status -ne "not-applicable") { throw "expected docs-only not-applicable" }
    if ($docsOnly.behavior_change_detected) { throw "docs-only must not be behavior" }
    if ($docsOnly.gaps.Count -ne 0) { throw "docs-only must not have gaps" }

    $sliceContractPath = Join-Path $tmpRoot "slice-contract.json"
    @{
        slice_id = "slice-001"
        verification_command = "python -m pytest test/unit/login_test.py"
    } | ConvertTo-Json | Set-Content -LiteralPath $sliceContractPath -Encoding UTF8

    Run-OptimizeTest plan --implementation-root $projectRoot --changed-files-json '["src/auth/login.py"]' --slice-contract $sliceContractPath --format json |
        Set-Content -LiteralPath (Join-Path $tmpRoot "plan.json") -Encoding UTF8
    if ($LASTEXITCODE -ne 0) { throw "plan command failed" }

    $plan = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "plan.json") | ConvertFrom-Json
    if ($plan.slice_id -ne "slice-001") { throw "unexpected slice_id" }
    if ($plan.expected_test_updates[0] -ne "test/regression/login_test.py") { throw "unexpected expected_test_updates" }

    Run-OptimizeTest check --implementation-root $projectRoot --changed-files-json '["src/auth/login.py"]' --test-files-json '["tests/login_test.py"]' --format json > (Join-Path $tmpRoot "outside-test-root.json")
    if ($LASTEXITCODE -eq 0) { throw "test outside test/ unexpectedly passed" }
    $outsideTestRoot = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "outside-test-root.json") | ConvertFrom-Json
    if ($outsideTestRoot.status -ne "fail") { throw "expected outside test root failure" }
    if ($outsideTestRoot.actual_test_updates[0] -ne "tests/login_test.py") { throw "unexpected outside test path" }
    if ($outsideTestRoot.gaps -notcontains "test_outside_project_test_root") { throw "missing outside test root gap" }

    Run-OptimizeTest check --implementation-root $projectRoot --changed-files-json '["src/auth/login.py"]' --test-files-json '["test/../src/fake_test.py"]' --format json > (Join-Path $tmpRoot "parent-path.json")
    if ($LASTEXITCODE -eq 0) { throw "parent path traversal unexpectedly passed" }

    Run-OptimizeTest record --implementation-root $projectRoot --case-id empty-evidence --source-files src/auth/login.py --test-files test/unit/login_test.py --command "python -m pytest test/unit/login_test.py" --result pass --format json > (Join-Path $tmpRoot "empty-evidence-record.json")
    if ($LASTEXITCODE -eq 0) { throw "pass record without evidence unexpectedly passed" }
    $emptyEvidence = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "empty-evidence-record.json") | ConvertFrom-Json
    if ($emptyEvidence.status -ne "unverified") { throw "expected empty evidence unverified" }
    if ($emptyEvidence.gaps -notcontains "missing_or_invalid_artifact_evidence") { throw "missing evidence gap" }

    Run-OptimizeTest init --implementation-root (Join-Path $tmpRoot "missing\project") --project-slug missing-project --initialize-test-root --policy-decision allow --slice-type test-complement --format json > (Join-Path $tmpRoot "missing-root-init.json")
    if ($LASTEXITCODE -eq 0) { throw "missing implementation root unexpectedly passed" }

    Run-OptimizeTest record --implementation-root $projectRoot --case-id waived-login-001 --source-files src/auth/login.py --test-files test/unit/login_test.py --command "" --result waived_by_user --format json > (Join-Path $tmpRoot "waived-record-missing-scope.json")
    if ($LASTEXITCODE -eq 0) { throw "waiver without scope unexpectedly passed" }
    $missingWaiver = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "waived-record-missing-scope.json") | ConvertFrom-Json
    if ($missingWaiver.status -ne "blocked") { throw "expected missing waiver blocked" }
    if ($missingWaiver.gaps -notcontains "missing_waived_scope") { throw "missing waived scope gap" }
    if ($missingWaiver.gaps -notcontains "missing_waiver_reason") { throw "missing waiver reason gap" }
    if ($missingWaiver.gaps -notcontains "missing_user_waiver_confirmation") { throw "missing waiver confirmation gap" }

    Run-OptimizeTest record --implementation-root $projectRoot --case-id waived-login-001 --source-files src/auth/login.py --test-files test/unit/login_test.py --command "" --result waived_by_user --waived-scope src/auth/login.py --waiver-reason "user accepted risk for this regression scope" --user-waiver-confirmed --format json |
        Set-Content -LiteralPath (Join-Path $tmpRoot "waived-record.json") -Encoding UTF8
    $waivedRecord = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "waived-record.json") | ConvertFrom-Json
    if ($waivedRecord.status -ne "recorded") { throw "expected waiver record status recorded" }
    if ($waivedRecord.case_result -ne "waived_by_user") { throw "expected waiver case_result" }
    if ($waivedRecord.case.last_result -ne "waived_by_user") { throw "expected waived case result" }
    if ($waivedRecord.case.fully_verified) { throw "waived case must not be fully verified" }

    Run-OptimizeTest record --implementation-root $projectRoot --case-id regression-login-001 --source-files src/auth/login.py --test-files test/unit/login_test.py --command "python -m pytest test/unit/login_test.py" --result pass --evidence codex_artifact/sample/test-output.txt --format json |
        Set-Content -LiteralPath (Join-Path $tmpRoot "record.json") -Encoding UTF8
    $passRecord = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tmpRoot "record.json") | ConvertFrom-Json
    if ($passRecord.status -ne "recorded") { throw "expected pass record status recorded" }
    if ($passRecord.case_result -ne "pass") { throw "expected pass case_result" }
    if ($passRecord.case.last_result -ne "pass") { throw "expected pass case result" }

    & py -3 wuyong-optimize-test/scripts/run_case_matrix.py --format json > (Join-Path $tmpRoot "case-matrix.json")
    if ($LASTEXITCODE -ne 0) { throw "case matrix failed" }
    & py -3 scripts/run_optimize_test_gate_selftest.py > (Join-Path $tmpRoot "gate-table.json")
    if ($LASTEXITCODE -ne 0) { throw "gate table selftest failed" }

    $manifestPath = Join-Path $projectRoot "test\test-manifest.json"
    $manifest = Get-Content -Raw -Encoding UTF8 -LiteralPath $manifestPath | ConvertFrom-Json
    $regressionCase = $manifest.cases | Where-Object { $_.case_id -eq "regression-login-001" } | Select-Object -First 1
    $waivedCase = $manifest.cases | Where-Object { $_.case_id -eq "waived-login-001" } | Select-Object -First 1
    if ($manifest.schema_version -ne "1.1") { throw "unexpected schema_version" }
    if ($manifest.test_root -ne "test") { throw "unexpected test_root" }
    if ($manifest.canonical_test_root -ne "test") { throw "unexpected canonical_test_root" }
    if ($manifest.execution_test_locations[0].status -ne "canonical") { throw "missing canonical execution test location" }
    if ($regressionCase.case_id -ne "regression-login-001") { throw "unexpected case_id" }
    if ($regressionCase.test_files[0] -ne "test/unit/login_test.py") { throw "unexpected test file" }
    if ($regressionCase.last_result -ne "pass") { throw "unexpected result" }
    if ($waivedCase.last_result -ne "waived_by_user") { throw "unexpected waived result" }
    if ($waivedCase.waived_scope[0] -ne "src/auth/login.py") { throw "unexpected waived scope" }
    if ($waivedCase.fully_verified) { throw "waived case must not be fully verified" }

    Write-Host "PASS wuyong-optimize-test self-test"
} finally {
    if (Test-Path -LiteralPath $tmpRoot) {
        Remove-Item -LiteralPath $tmpRoot -Recurse -Force
    }
}
