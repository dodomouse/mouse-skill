$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Fixture = Join-Path $Root "selftests/fixtures/minimal-business-kb"

function Invoke-Python3 {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ScriptPath,
        [Parameter(ValueFromRemainingArguments = $true)]
        [string[]]$Arguments
    )

    $pythonCommand = $null
    $pythonPrefix = @()

    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        & $pyLauncher.Source -3 -c "import sys; raise SystemExit(0 if sys.version_info[0] == 3 else 1)"
        if ($LASTEXITCODE -eq 0) {
            $pythonCommand = $pyLauncher.Source
            $pythonPrefix = @("-3")
        }
    }

    if (-not $pythonCommand) {
        $python = Get-Command python -ErrorAction SilentlyContinue
        if ($python) {
            & $python.Source -c "import sys; raise SystemExit(0 if sys.version_info[0] == 3 else 1)"
            if ($LASTEXITCODE -eq 0) {
                $pythonCommand = $python.Source
            }
        }
    }

    if (-not $pythonCommand) {
        throw "Python 3 is required but neither 'py -3' nor 'python' is available."
    }

    & $pythonCommand @pythonPrefix $ScriptPath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Python command failed with exit code ${LASTEXITCODE}: $ScriptPath"
    }
}

Invoke-Python3 (Join-Path $Root "scripts/business_kb_inventory.py") --kb-root $Fixture --format json
Invoke-Python3 (Join-Path $Root "scripts/business_source_lint.py") --source-registry (Join-Path $Fixture "sources/source-registry.yml") --format json
Invoke-Python3 (Join-Path $Root "scripts/business_claim_lint.py") --claims (Join-Path $Fixture "graph/claim-source-map.jsonl") --source-registry (Join-Path $Fixture "sources/source-registry.yml") --format json
Invoke-Python3 (Join-Path $Root "scripts/business_graph_validate.py") --ontology (Join-Path $Fixture "graph/ontology.yml") --nodes (Join-Path $Fixture "graph/nodes.jsonl") --edges (Join-Path $Fixture "graph/edges.jsonl") --format json
Invoke-Python3 (Join-Path $Root "scripts/business_kb_validate.py") --kb-root $Fixture --format json
Invoke-Python3 (Join-Path $Root "scripts/consolidated_intake_selftest.py")
Invoke-Python3 (Join-Path $Root "scripts/business_context_projection_selftest.py")
Invoke-Python3 (Join-Path $Root "scripts/business_map_lifecycle_selftest.py")
Invoke-Python3 (Join-Path $Root "scripts/business_map_cli_e2e_selftest.py")
$SafeNetSelftestAdapter = Join-Path $Root "scripts/windows/safenet_selftest_adapter.py.source"
Invoke-Python3 $SafeNetSelftestAdapter --selftest
Invoke-Python3 $SafeNetSelftestAdapter (Join-Path $Root "scripts/business_map_acceptance_matrix_selftest.py")
Invoke-Python3 (Join-Path $Root "scripts/business_kb_bootstrap_selftest.py")
Invoke-Python3 (Join-Path $Root "scripts/business_graph_ir_adapter_selftest.py")
