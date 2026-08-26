$ErrorActionPreference = "Stop"
$ModuleDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$FailureCode = 0
$SkippedChecks = [System.Collections.Generic.List[string]]::new()
$RequiredSkipDetected = $false

function Invoke-PythonSelftest {
    param([Parameter(Mandatory = $true)][string]$Path)

    $PreviousErrorActionPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $OutputLines = @(& py -3 -X utf8 -B $Path 2>&1 | ForEach-Object { $_.ToString() })
        $ChildExitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $PreviousErrorActionPreference
    }
    $OutputLines | Write-Output
    if ($ChildExitCode -ne 0) {
        $script:FailureCode = $ChildExitCode
        return
    }

    $DetailedSkips = @(
        $OutputLines | Where-Object { $_ -match '(?i)\.\.\.\s+skipped\b' }
    )
    $BareOrStructuredSkips = @(
        $OutputLines | Where-Object {
            $_ -match '(?i)^\s*SKIP(?:\s|:|$)' -or
            $_ -match '(?i)\[healthcheck\]\[skip\]' -or
            $_ -match '(?i)\bstatus\s*[:=]\s*skip\b'
        }
    )
    $ReportedSkipCount = 0
    foreach ($Line in $OutputLines) {
        if ($Line -match '(?i)skipped=(\d+)') {
            $ReportedSkipCount = [Math]::Max($ReportedSkipCount, [int]$Matches[1])
        }
    }
    $OptionalSkipCount = 0
    foreach ($Line in $DetailedSkips) {
        if (
            $Line -match '^test_real_symlink_install_is_idempotent_and_switches_modes\b' -and
            $Line -match '(?i)\.\.\.\s+skipped\b' -and
            $Line -match '\[WinError 1314\]'
        ) {
            if (-not $script:SkippedChecks.Contains('archify-real-symlink-install')) {
                $script:SkippedChecks.Add('archify-real-symlink-install')
            }
            $OptionalSkipCount += 1
        }
        else {
            $script:RequiredSkipDetected = $true
        }
    }
    if ($ReportedSkipCount -gt $OptionalSkipCount) {
        $script:RequiredSkipDetected = $true
    }
    if ($BareOrStructuredSkips.Count -gt 0) {
        $script:RequiredSkipDetected = $true
    }
}

$Selftests = @(
    "$ModuleDir/selftests/test_diagram_renderer.py",
    "$ModuleDir/selftests/test_diagram_validator.py",
    "$ModuleDir/selftests/test_diagram_patcher.py",
    "$ModuleDir/selftests/test_bundled_archify_entrypoint.py",
    "$ModuleDir/selftests/test_run_bundled_archify.py"
)
foreach ($Selftest in $Selftests) {
    Invoke-PythonSelftest $Selftest
    if ($FailureCode -ne 0) {
        break
    }
}

$Status = if ($FailureCode -ne 0) { "FAIL" } elseif ($RequiredSkipDetected) { "UNVERIFIED" } else { "PASS" }
if ($RequiredSkipDetected -and -not $SkippedChecks.Contains('unclassified-required-skip')) {
    $SkippedChecks.Add('unclassified-required-skip')
}
$Payload = [ordered]@{
    status = $Status
    skipped_checks = @($SkippedChecks)
    coverage_complete = ($FailureCode -eq 0 -and $SkippedChecks.Count -eq 0)
    required_checks_complete = ($FailureCode -eq 0 -and -not $RequiredSkipDetected)
}
$Payload | ConvertTo-Json -Compress | Write-Output
if ($FailureCode -ne 0) {
    exit $FailureCode
}
if ($Status -eq "PASS") {
    Write-Output "PASS wuyong-diagram-designer self-test"
}
