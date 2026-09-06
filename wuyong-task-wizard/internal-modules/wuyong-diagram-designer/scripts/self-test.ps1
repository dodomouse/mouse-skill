$ErrorActionPreference = "Stop"
$ModuleDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$FailureCode = 0
$SkippedChecks = [System.Collections.Generic.List[string]]::new()
$RequiredSkipDetected = $false
$PythonCommand = $null
$PythonPrefix = @()
foreach ($CommandName in @("py", "python", "python3")) {
    $Candidate = Get-Command $CommandName -ErrorAction SilentlyContinue
    if (-not $Candidate) { continue }
    $Prefix = if ($CommandName -eq "py") { @("-3") } else { @() }
    try {
        & $Candidate.Source @Prefix -c "import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)" 2>$null
        if ($LASTEXITCODE -eq 0) {
            $PythonCommand = $Candidate.Source
            $PythonPrefix = $Prefix
            break
        }
    } catch {
    }
}
if (-not $PythonCommand) {
    throw "Python 3 is required; tried py -3, python, and python3."
}

function Invoke-PythonSelftest {
    param([Parameter(Mandatory = $true)][string]$Path)

    $PreviousErrorActionPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $OutputLines = @(& $PythonCommand @PythonPrefix -X utf8 -B $Path 2>&1 | ForEach-Object { $_.ToString() })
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
    foreach ($Line in $DetailedSkips) {
        $script:RequiredSkipDetected = $true
    }
    if ($ReportedSkipCount -gt 0) {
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
    "$ModuleDir/selftests/test_archify_provider_hub_contract.py",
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
