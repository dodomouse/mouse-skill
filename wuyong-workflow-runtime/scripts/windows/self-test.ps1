$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$repoDir = Split-Path -Parent $skillDir

function Fail {
    param([string]$Message)
    Write-Error "FAIL: $Message"
    exit 1
}

function Require-File {
    param([string]$RelativePath)
    $path = Join-Path $skillDir $RelativePath
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { Fail "missing $RelativePath" }
}

function Invoke-Python3 {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $cmd) { $cmd = Get-Command py -ErrorAction SilentlyContinue }
    if ($null -eq $cmd) { $cmd = Get-Command python3 -ErrorAction SilentlyContinue }
    if ($null -eq $cmd) { Fail "python, py, or python3 is required" }
    if ($cmd.Name -ieq "py.exe" -or $cmd.Name -ieq "py") {
        & $cmd.Source -3 @Arguments
    } else {
        & $cmd.Source @Arguments
    }
    if ($LASTEXITCODE -ne 0) {
        Fail "Python command failed with exit code $LASTEXITCODE`: $($Arguments -join ' ')"
    }
}

function Require-Contains {
    param([string]$RelativePath, [string]$Needle)
    $path = Join-Path $skillDir $RelativePath
    $text = Get-Content -LiteralPath $path -Raw -Encoding UTF8
    if ($text.Contains($Needle)) { return }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $cmd) { $cmd = Get-Command py -ErrorAction SilentlyContinue }
    if ($null -eq $cmd) { $cmd = Get-Command python3 -ErrorAction SilentlyContinue }
    if ($null -eq $cmd) { Fail "$RelativePath missing marker: $Needle" }
    $containsCheck = @'
import sys
from pathlib import Path
path = Path(sys.argv[1])
needle = sys.argv[2]
text = path.read_bytes().decode()
raise SystemExit(0 if needle in text else 1)
'@
    if ($cmd.Name -ieq "py.exe" -or $cmd.Name -ieq "py") {
        & $cmd.Source -3 -c $containsCheck $path $Needle
    } else {
        & $cmd.Source -c $containsCheck $path $Needle
    }
    if ($LASTEXITCODE -ne 0) { Fail "$RelativePath missing marker: $Needle" }
}

Require-File "SKILL.md"
Require-File "VERSION"
Require-File "skill.capability.json"
Require-File "README.md"
Require-File "references/runtime-contract.md"
Require-File "references/runner-contract.md"
Require-File "references/workflow-patterns.md"
Require-File "references/pattern-compiler.md"
Require-File "references/wizard-integration.md"
Require-File "templates/runtime-code-root-readme.md"
Require-File "templates/workflow-runtime-contract.json"
Require-File "templates/workflow-state.schema.json"
Require-File "templates/worker-prompt.md"
Require-File "templates/verifier-prompt.md"
Require-File "templates/synthesis-template.md"
Require-File "templates/closeout-template.md"
Require-File "templates/work-unit.json"
Require-File "templates/worker-result.json"
Require-File "templates/verifier-result.json"
Require-File "templates/finding.schema.json"
Require-File "templates/evidence-ledger.schema.json"
Require-File "templates/conflict-matrix.schema.json"
Require-File "templates/host-delegation-packet.schema.json"
Require-File "templates/result-intake-manifest.schema.json"
Require-File "templates/workflow-status.schema.json"
Require-File "templates/ref-matrix.schema.json"
Require-File "templates/ref-result.schema.json"
Require-File "templates/ref-history-synthesis.schema.json"
Require-File "templates/loop-policy.schema.json"
Require-File "templates/loop-state.schema.json"
Require-File "templates/loop-iteration-result.schema.json"
Require-File "templates/loop-summary.schema.json"
Require-File "templates/artifact-index.schema.json"
Require-File "templates/workflow-audit.schema.json"
Require-File "templates/resume-packet.schema.json"
Require-File "templates/workflow-repair-plan.schema.json"
Require-File "templates/checkpoint-summary.schema.json"
Require-File "templates/wizard-workflow-intent.schema.json"
Require-File "templates/workflowd-policy.schema.json"
Require-File "templates/auto-agent-driver-policy.schema.json"
Require-File "templates/background-runtime-state.schema.json"
Require-File "templates/auto-workflow-packet.schema.json"
Require-File "templates/autonomous-loop-state.schema.json"
Require-File "selftests/sample-workflow-runtime-contract.md"
Require-File "selftests/sample-workflow-contract.json"
Require-File "selftests/sample-slice-contract.json"
Require-File "selftests/sample-ref-slice-contract.json"
Require-File "selftests/sample-refs.json"
Require-File "selftests/sample-refs-list.json"
Require-File "selftests/sample-work-units.json"
Require-File "selftests/sample-ref-result.json"
Require-File "selftests/sample-loop-slice-contract.json"
Require-File "selftests/sample-loop-iteration-result-continue.json"
Require-File "selftests/sample-loop-iteration-result-stop.json"
Require-File "selftests/sample-loop-verification-unverified.json"
Require-File "selftests/sample-wizard-intent-analysis.json"
Require-File "selftests/sample-wizard-intent-ref-analysis.json"
Require-File "selftests/sample-wizard-intent-loop.json"
Require-File "selftests/sample-wizard-intent-no-workflow.json"
Require-File "selftests/sample-worker-result.json"
Require-File "selftests/sample-worker-result-multiple-findings.json"
Require-File "selftests/sample-worker-result-duplicate-finding.json"
Require-File "selftests/sample-verifier-result.json"
Require-File "selftests/sample-verifier-result-false-positive.json"
Require-File "selftests/sample-verifier-result-conflict.json"
Require-File "selftests/sample-verification-pass-with-evidence.json"
Require-File "selftests/sample-verification-fail.json"
Require-File "selftests/sample-verification-unverified.json"
Require-File "scripts/workflow_pattern_compiler.py"
Require-File "scripts/workflow_orchestrator.py"
Require-File "scripts/workflow_wizard_bridge.py"
Require-File "scripts/workflowd.py"
Require-File "scripts/auto_agent_driver.py"
Require-File "scripts/release_readiness.py"

$version = (Get-Content -LiteralPath (Join-Path $skillDir "VERSION") -Raw -Encoding UTF8).Trim()
if ($version -ne "2.3") { Fail "VERSION must be 2.3" }

$null = Get-Content -LiteralPath (Join-Path $skillDir "skill.capability.json") -Raw -Encoding UTF8 | ConvertFrom-Json

Require-Contains "SKILL.md" "name: wuyong-workflow-runtime"
Require-Contains "SKILL.md" "Direct Execution 不要求一次"
Require-Contains "SKILL.md" "不创建独立 lifecycle"
Require-Contains "SKILL.md" "admission-before-artifact"
Require-Contains "SKILL.md" "no-runtime-artifact"
Require-Contains "SKILL.md" "contract-required"
Require-Contains "SKILL.md" "full-runtime"
Require-Contains "SKILL.md" "active_slice_limit: 1"
Require-Contains "SKILL.md" "wuyong-runtime-foundation.spawn-driver"
Require-Contains "SKILL.md" "runtime_agent_id|spawn_call_id"
Require-Contains "SKILL.md" "role checklist"
Require-Contains "SKILL.md" "delegation_decision: single_agent_fallback"
Require-Contains "SKILL.md" "real_parallel_required=true"
Require-Contains "SKILL.md" "started_at"
Require-Contains "SKILL.md" "minimum_assignment_count: 2"
Require-Contains "SKILL.md" "single_agent_is_not_real_parallel"
Require-Contains "references/runtime-contract.md" "execution_time_overlap: true"
Require-Contains "SKILL.md" "## Bounded Recovery"
Require-Contains "SKILL.md" "max_iterations: 10"
Require-Contains "SKILL.md" "same_failure_limit: 3"
Require-Contains "SKILL.md" "no_progress_limit: 2"
Require-Contains "SKILL.md" "failure fingerprint"
Require-Contains "SKILL.md" "unknown-outcome reconciliation"
Require-Contains "SKILL.md" "evidence links"
Require-Contains "SKILL.md" "## Resume 与 Evidence"
Require-Contains "SKILL.md" "partial|blocked|unverified"
Require-Contains "SKILL.md" "completion_authority: Verification Gate"
Require-Contains "SKILL.md" "兼容/显式检查，不创建 artifact"
Require-Contains "references/runtime-contract.md" "Role-only plans, same-session role play"
Require-Contains "references/runtime-contract.md" "finding_index_path"
Require-Contains "references/runtime-contract.md" "host_delegation_packet_path"
Require-Contains "references/runtime-contract.md" "host_delegation_packet_md_path"
Require-Contains "references/runner-contract.md" "project-local foundation code root"
Require-Contains "references/runner-contract.md" "output_captured"
Require-Contains "references/runner-contract.md" "output_truncated"
Require-Contains "references/runner-contract.md" "oracle_status"
Require-Contains "references/runner-contract.md" "oracle_type"
Require-Contains "templates/autonomous-loop-state.schema.json" '"output_captured"'
Require-Contains "templates/autonomous-loop-state.schema.json" '"output_truncated"'
Require-Contains "templates/autonomous-loop-state.schema.json" '"oracle_status"'
Require-Contains "templates/autonomous-loop-state.schema.json" '"oracle_type"'
Require-Contains "references/workflow-patterns.md" "adversarial-verification"
Require-Contains "references/workflow-patterns.md" "finding-level verifier"
Require-Contains "references/workflow-patterns.md" "cross-work-unit"
Require-Contains "references/workflow-patterns.md" "ref matrix"
Require-Contains "references/workflow-patterns.md" "loop planner"
Require-Contains "references/wizard-integration.md" "Managed Workflow modifier"
Require-Contains "references/wizard-integration.md" "Direct Execution"
Require-Contains "templates/workflow-runtime-contract.json" '"canonical_habit_skill": "wuyong-habit"'
Require-Contains "scripts/workflow_orchestrator.py" "host_delegation_packet_md_path"
Require-Contains "scripts/workflow_orchestrator.py" "result_intake_manifest_md_path"
Require-Contains "scripts/workflow_orchestrator.py" "workflow_status"
Require-Contains "scripts/workflow_orchestrator.py" "next_action_ready"
Require-Contains "scripts/workflow_pattern_compiler.py" "compile-ref-matrix-analysis"
Require-Contains "scripts/workflow_orchestrator.py" "build-ref-matrix"
Require-Contains "scripts/workflow_orchestrator.py" "plan-ref-worktrees"
Require-Contains "scripts/workflow_orchestrator.py" "build-ref-cache-manifest"
Require-Contains "scripts/workflow_orchestrator.py" "synthesize-ref-history"
Require-Contains "scripts/workflow_orchestrator.py" "ref_matrix_ready"
Require-Contains "scripts/workflow_orchestrator.py" "ref_worktree_plan_ready"
Require-Contains "scripts/workflow_orchestrator.py" "ref_cache_manifest_ready"
Require-Contains "scripts/workflow_orchestrator.py" "ref_history_synthesized"
Require-Contains "scripts/workflow_orchestrator.py" "skipped-worktree-git-unavailable"
Require-Contains "scripts/workflow_orchestrator.py" "ref_matrix"
Require-Contains "scripts/workflow_orchestrator.py" "ref_history_synthesis"
Require-Contains "scripts/workflow_pattern_compiler.py" "loop_planner_supported"
Require-Contains "scripts/workflow_orchestrator.py" "initialize-loop"
Require-Contains "scripts/workflow_orchestrator.py" "plan-next-iteration"
Require-Contains "scripts/workflow_orchestrator.py" "export-loop-delegation"
Require-Contains "scripts/workflow_orchestrator.py" "ingest-loop-result"
Require-Contains "scripts/workflow_orchestrator.py" "evaluate-loop-iteration"
Require-Contains "scripts/workflow_orchestrator.py" "loop-status"
Require-Contains "scripts/workflow_orchestrator.py" "synthesize-loop"
Require-Contains "scripts/workflow_orchestrator.py" "loop_state"
Require-Contains "scripts/workflow_orchestrator.py" "loop_summary"
Require-Contains "scripts/workflow_orchestrator.py" "build-artifact-index"
Require-Contains "scripts/workflow_orchestrator.py" "audit-workflow"
Require-Contains "scripts/workflow_orchestrator.py" "export-resume-packet"
Require-Contains "scripts/workflow_orchestrator.py" "repair-workflow-state"
Require-Contains "scripts/workflow_orchestrator.py" "export-checkpoint-summary"
Require-Contains "scripts/workflow_orchestrator.py" "artifact_index"
Require-Contains "scripts/workflow_orchestrator.py" "workflow_audit"
Require-Contains "scripts/workflow_orchestrator.py" "resume_packet"
Require-Contains "scripts/workflow_orchestrator.py" "checkpoint_summary"
Require-Contains "scripts/workflow_wizard_bridge.py" "classify-route"
Require-Contains "scripts/workflow_wizard_bridge.py" "recommend-pattern"
Require-Contains "scripts/workflow_wizard_bridge.py" "build-wizard-route-packet"
Require-Contains "scripts/workflow_wizard_bridge.py" "compile-from-wizard"
Require-Contains "scripts/workflow_wizard_bridge.py" "resume-from-wizard"
Require-Contains "scripts/workflow_wizard_bridge.py" "prepare-auto-workflow"
Require-Contains "scripts/workflow_wizard_bridge.py" "start-auto-workflow"
Require-Contains "scripts/workflow_wizard_bridge.py" "branch_inference_status"
Require-Contains "scripts/workflow_wizard_bridge.py" "foundation_code_root_missing"
Require-Contains "scripts/workflow_wizard_bridge.py" "--refs"
Require-Contains "scripts/workflow_wizard_bridge.py" "--work-units"
Require-Contains "scripts/workflow_wizard_bridge.py" "--allow-output-outside-runtime-root"
Require-Contains "scripts/workflow_wizard_bridge.py" "is_under"
Require-Contains "scripts/workflow_wizard_bridge.py" "output_outside_runtime_root"
Require-Contains "scripts/workflow_wizard_bridge.py" "route_material"
Require-Contains "scripts/workflow_wizard_bridge.py" "wizard_next_action_record"
Require-Contains "scripts/workflow_orchestrator.py" "auto-run"
Require-Contains "scripts/workflow_orchestrator.py" "start-background-runtime"
Require-Contains "scripts/workflow_orchestrator.py" "stop-background-runtime"
Require-Contains "scripts/workflow_orchestrator.py" "background-runtime-status"
Require-Contains "scripts/workflowd.py" "workflowd-state.json"
Require-Contains "scripts/auto_agent_driver.py" "run-prompt"
Require-Contains "templates/workflowd-policy.schema.json" "workflowd_enabled"
Require-Contains "templates/workflowd-policy.schema.json" "raw_evidence_policy"
Require-Contains "templates/auto-agent-driver-policy.schema.json" "agent_command_templates"
Require-Contains "templates/background-runtime-state.schema.json" "active_workflows"
Require-Contains "templates/auto-workflow-packet.schema.json" "workflow_execution_mode"
Require-Contains "skill.capability.json" "supported_wizard_bridge_commands"
Require-Contains "skill.capability.json" "supported_compiler_commands"
Require-Contains "skill.capability.json" "supported_orchestration_commands"
Require-Contains "skill.capability.json" "current_features"
Require-Contains "skill.capability.json" "admission-before-artifact"
Require-Contains "skill.capability.json" "workflowd"
Require-Contains "skill.capability.json" "auto_agent_driver"
Require-Contains "scripts/release_readiness.py" "workflow-runtime-release-readiness-v2"
Require-Contains "templates/wizard-workflow-intent.schema.json" "selected_menu_branch"
Require-Contains "templates/wizard-workflow-intent.schema.json" '"1"'
Require-Contains "templates/wizard-workflow-intent.schema.json" '"6"'

Require-File "../wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/MODULE.md"
Require-File "../wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/scripts/init_project_runtime.py"

$skillText = Get-Content -LiteralPath (Join-Path $skillDir "SKILL.md") -Raw -Encoding UTF8
$skillText = $skillText -replace "`r`n", "`n"
if (-not $skillText.StartsWith("---`n")) { Fail "SKILL.md missing frontmatter" }
$end = $skillText.IndexOf("`n---`n", 4)
if ($end -lt 0) { Fail "SKILL.md frontmatter is not closed" }
$frontmatter = $skillText.Substring(4, $end - 4)
$keys = @()
foreach ($line in ($frontmatter -split "`n")) {
    if ($line.Trim()) { $keys += (($line -split ":", 2)[0].Trim()) }
}
if (($keys.Count -ne 2) -or ($keys[0] -ne "name") -or ($keys[1] -ne "description")) {
    Fail "frontmatter keys must be name, description only: $($keys -join ', ')"
}

Push-Location $repoDir
try {
    Invoke-Python3 "wuyong-workflow-runtime/scripts/workflow_pattern_compiler.py" "list-patterns" "--format" "json" | Out-Null
    $metadataCheck = @'
import json
import subprocess
import sys

capability_path, orchestrator = sys.argv[1:3]
commands = json.load(open(capability_path, encoding="utf-8"))["runtime"]["supported_orchestration_commands"]
for command in commands:
    proc = subprocess.run([sys.executable, orchestrator, command, "--help"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if proc.returncode != 0:
        raise SystemExit(f"orchestrator command declared in metadata but missing from CLI: {command}")
loop_commands = {
    "initialize-loop",
    "plan-next-iteration",
    "export-loop-delegation",
    "ingest-loop-result",
    "evaluate-loop-iteration",
    "loop-status",
    "synthesize-loop",
}
missing = loop_commands - set(commands)
if missing:
    raise SystemExit(f"missing loop commands in capability metadata: {sorted(missing)}")
v09_commands = {
    "build-artifact-index",
    "audit-workflow",
    "export-resume-packet",
    "repair-workflow-state",
    "export-checkpoint-summary",
}
missing = v09_commands - set(commands)
if missing:
    raise SystemExit(f"missing v0.9 commands in capability metadata: {sorted(missing)}")
v11_commands = {
    "auto-run",
    "start-background-runtime",
    "stop-background-runtime",
    "background-runtime-status",
}
missing = v11_commands - set(commands)
if missing:
    raise SystemExit(f"missing v1.1 commands in capability metadata: {sorted(missing)}")
capability = json.load(open(capability_path, encoding="utf-8"))
runtime = capability["runtime"]
expected_verification_contract = {
    "output_field": "output_captured",
    "truncation_field": "output_truncated",
    "oracle_field": "oracle_status",
    "oracle_type_field": "oracle_type",
    "oracle_types": ["output_contains", "json_equals"],
    "oracle_statuses": ["pass", "fail", "unverified"],
    "pass_requires": [
        "returncode_contract_satisfied",
        "output_captured=true",
        "output_truncated=false",
        "oracle_type_nonempty",
        "oracle_status=pass",
    ],
}
if runtime.get("verification_command_result_contract") != expected_verification_contract:
    raise SystemExit("verification command result capability contract drifted")
bridge_commands = set(runtime.get("supported_wizard_bridge_commands", []))
missing_bridge = {"prepare-auto-workflow", "start-auto-workflow"} - bridge_commands
if missing_bridge:
    raise SystemExit(f"missing v1.1 bridge commands in capability metadata: {sorted(missing_bridge)}")
features = set(runtime.get("current_features", []))
required_features = {
    "admission-before-artifact",
    "control-only-no-runtime-artifact",
    "direct-execution-bypasses-workflow-admission",
    "public-workflow-modifier",
    "canonical-habit-profile-authority",
    "implicit-auto-profile-resolution",
    "artifact-root-only",
    "verification-gate-completion-authority",
}
missing_features = required_features - features
if missing_features:
    raise SystemExit(f"missing current feature markers in capability metadata: {sorted(missing_features)}")
'@
    $metadataCheckPath = New-TemporaryFile
    try {
        Set-Content -LiteralPath $metadataCheckPath -Value $metadataCheck -Encoding UTF8
        Invoke-Python3 $metadataCheckPath (Join-Path $skillDir "skill.capability.json") (Join-Path $skillDir "scripts/workflow_orchestrator.py") | Out-Null
    } finally {
        Remove-Item -LiteralPath $metadataCheckPath -Force -ErrorAction SilentlyContinue
    }
    Invoke-Python3 "scripts/sync_skill_capabilities.py" "--skill" "wuyong-workflow-runtime" "--check" | Out-Null
    Invoke-Python3 (Join-Path $skillDir "selftests/test_foundation_assignment_protocol.py") | Out-Null

    $cacheFixtureRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("wuyong-workflow-runtime-cache-" + [System.Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $cacheFixtureRoot -Force | Out-Null
    try {
        $cacheImplementationRoot = Join-Path $cacheFixtureRoot "project"
        $cacheContextRoot = Join-Path $cacheImplementationRoot "codex_context"
        $cacheArtifactRoot = Join-Path $cacheImplementationRoot "codex_artifact"
        $cacheRuntimeRoot = Join-Path $cacheArtifactRoot "aiskill-runtime"
        New-Item -ItemType Directory -Path $cacheImplementationRoot -Force | Out-Null
        Invoke-Python3 `
            "wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/scripts/init_project_runtime.py" `
            "--implementation-root" $cacheImplementationRoot `
            "--context-root" $cacheContextRoot `
            "--artifact-root" $cacheArtifactRoot `
            "--format" "json" | Out-Null

        $cacheResultPath = Join-Path $cacheFixtureRoot "ref-cache-hit-result.json"
        $cachePayload = [ordered]@{
            cache_key = "ref:windows-cache-fixture"
            run_id = "run-cache-synthetic"
            runtime_agent_id = "agent-cache-synthetic"
            work_unit_id = "unit-cache-synthetic"
            assignment_id = "assignment-cache-synthetic"
            result_reference = $cacheResultPath
            scope = "refs/heads/cache-fixture"
            status = "done"
            one_line_result = "Synthetic Windows cache fixture."
            evidence_links = @("ARTIFACT_ROOT/aiskill-runtime/runs/synthetic/evidence/cache-hit.json")
        }
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllText(
            $cacheResultPath,
            (($cachePayload | ConvertTo-Json -Depth 6) + [Environment]::NewLine),
            $utf8NoBom
        )

        $foundationctl = Join-Path $cacheContextRoot "wuyong-runtime-foundation/foundationctl.py"
        $cacheStoreRaw = Invoke-Python3 `
            $foundationctl `
            "--runtime-root" $cacheRuntimeRoot `
            "cache" "store" `
            "--result" $cacheResultPath `
            "--format" "json"
        $cacheStore = ($cacheStoreRaw -join "`n") | ConvertFrom-Json
        if ($cacheStore.status -ne "stored") { Fail "Windows cache fixture was not stored" }
        if ($cacheStore.cache_key -ne $cachePayload.cache_key) { Fail "Windows cache fixture key changed during store" }
        if ([bool]$cacheStore.verified_completion) { Fail "cache store must not claim verified completion" }

        $cacheLookupRaw = Invoke-Python3 `
            $foundationctl `
            "--runtime-root" $cacheRuntimeRoot `
            "cache" "lookup" `
            "--cache-key" $cachePayload.cache_key `
            "--format" "json"
        $cacheLookup = ($cacheLookupRaw -join "`n") | ConvertFrom-Json
        if ($cacheLookup.status -ne "found") { Fail "Windows cache fixture lookup did not restore the result" }
        if ([bool]$cacheLookup.verified_completion) { Fail "cache lookup must not claim verified completion" }
        foreach ($field in @("run_id", "work_unit_id", "assignment_id", "result_reference")) {
            if ($cacheLookup.result.$field -ne $cachePayload.$field) {
                Fail "Windows cache fixture lookup changed binding field $field"
            }
        }
    } finally {
        Remove-Item -LiteralPath $cacheFixtureRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
} finally {
    Pop-Location
}

Write-Host "PASS: wuyong-workflow-runtime self-test"
