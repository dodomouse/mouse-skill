$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$tmpRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("wuyong-runtime-foundation-" + [System.Guid]::NewGuid().ToString("N"))
$impl = Join-Path $tmpRoot "project"
$contextRoot = Join-Path $impl "codex_context"
$artifactRoot = Join-Path $impl "codex_artifact"
New-Item -ItemType Directory -Force -Path $impl | Out-Null

function Invoke-Python3 {
    $candidates = @(
        @{ Command = "py"; Prefix = @("-3") },
        @{ Command = "python3"; Prefix = @() },
        @{ Command = "python"; Prefix = @() }
    )
    foreach ($candidate in $candidates) {
        $cmd = Get-Command $candidate.Command -ErrorAction SilentlyContinue
        if ($null -ne $cmd) {
            & $cmd.Source @($candidate.Prefix + $args)
            if ($LASTEXITCODE -ne 0) {
                throw "Python command failed with exit code $LASTEXITCODE"
            }
            return
        }
    }
    throw "Python 3 is required"
}

try {
    Invoke-Python3 (Join-Path $skillDir "selftests/test_runtime_contract.py")
    Invoke-Python3 (Join-Path $skillDir "scripts/init_project_runtime.py") --implementation-root $impl --context-root $contextRoot --artifact-root $artifactRoot --format json | Out-Null
    $codeRoot = Join-Path $contextRoot "wuyong-runtime-foundation"
    $runtimeRoot = Join-Path $artifactRoot "aiskill-runtime"
    $ctl = Join-Path $codeRoot "foundationctl.py"
    foreach ($path in @(
        $ctl,
        (Join-Path $codeRoot "runtime.policy.json"),
        (Join-Path $codeRoot "runtime_core.py"),
        (Join-Path $runtimeRoot "runtime.sqlite")
    )) {
        if (-not (Test-Path -LiteralPath $path)) { throw "Missing required file: $path" }
    }
    $policy = Get-Content -LiteralPath (Join-Path $codeRoot "runtime.policy.json") -Raw
    foreach ($marker in @("worker agents commit", "old Supervisor runtime scheduler", "raw evidence in codex_context")) {
        if ($policy -notlike "*$marker*") { throw "Missing policy marker: $marker" }
    }
    $env:WUYONG_RUNTIME_FOUNDATION_ARTIFACT_ROOT = $runtimeRoot
    Invoke-Python3 $ctl status --implementation-root $impl --format json | Out-Null
    Invoke-Python3 $ctl primitive list --format json | Out-Null
    Invoke-Python3 $ctl primitive validate --contract (Join-Path $codeRoot "selftests/sample-primitive-contract.json") --format json | Out-Null
    Invoke-Python3 $ctl cache lookup --cache-key missing --format json | Out-Null
    Write-Host "PASS: wuyong-runtime-foundation Windows self-test"
} finally {
    Remove-Item -LiteralPath $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue
}
