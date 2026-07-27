#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"
repo_dir="$(cd "$skill_dir/.." && pwd)"

fail() {
  echo "FAIL: $1" >&2
  exit 1
}

require_file() {
  [[ -f "$skill_dir/$1" ]] || fail "missing $1"
}

require_contains() {
  local file="$1"
  local needle="$2"
  rg -q --text -F "$needle" "$skill_dir/$file" || fail "$file missing marker: $needle"
}

require_file_abs() {
  [[ -f "$1" ]] || fail "missing generated file $1"
}

require_file "SKILL.md"
require_file "VERSION"
require_file "skill.capability.json"
require_file "README.md"
require_file "references/runtime-contract.md"
require_file "references/runner-contract.md"
require_file "references/workflow-patterns.md"
require_file "references/pattern-compiler.md"
require_file "references/wizard-integration.md"
require_file "templates/runtime-code-root-readme.md"
require_file "templates/workflow-runtime-contract.json"
require_file "templates/workflow-state.schema.json"
require_file "templates/worker-prompt.md"
require_file "templates/verifier-prompt.md"
require_file "templates/synthesis-template.md"
require_file "templates/closeout-template.md"
require_file "templates/work-unit.json"
require_file "templates/worker-result.json"
require_file "templates/verifier-result.json"
require_file "templates/finding.schema.json"
require_file "templates/evidence-ledger.schema.json"
require_file "templates/conflict-matrix.schema.json"
require_file "templates/host-delegation-packet.schema.json"
require_file "templates/result-intake-manifest.schema.json"
require_file "templates/workflow-status.schema.json"
require_file "templates/ref-matrix.schema.json"
require_file "templates/ref-result.schema.json"
require_file "templates/ref-history-synthesis.schema.json"
require_file "templates/loop-policy.schema.json"
require_file "templates/loop-state.schema.json"
require_file "templates/loop-iteration-contract.schema.json"
require_file "templates/loop-iteration-result.schema.json"
require_file "templates/loop-event.schema.json"
require_file "templates/loop-summary.schema.json"
require_file "templates/artifact-index.schema.json"
require_file "templates/workflow-audit.schema.json"
require_file "templates/resume-packet.schema.json"
require_file "templates/workflow-repair-plan.schema.json"
require_file "templates/checkpoint-summary.schema.json"
require_file "templates/wizard-workflow-intent.schema.json"
require_file "templates/workflowd-policy.schema.json"
require_file "templates/auto-agent-driver-policy.schema.json"
require_file "templates/background-runtime-state.schema.json"
require_file "templates/auto-workflow-packet.schema.json"
require_file "templates/autonomous-loop-state.schema.json"
require_file "selftests/sample-workflow-runtime-contract.md"
require_file "selftests/sample-workflow-contract.json"
require_file "selftests/sample-slice-contract.json"
require_file "selftests/sample-ref-slice-contract.json"
require_file "selftests/sample-refs.json"
require_file "selftests/sample-refs-list.json"
require_file "selftests/sample-work-units.json"
require_file "selftests/sample-ref-result.json"
require_file "selftests/sample-loop-slice-contract.json"
require_file "selftests/sample-loop-iteration-result-continue.json"
require_file "selftests/sample-loop-iteration-result-stop.json"
require_file "selftests/sample-loop-verification-unverified.json"
require_file "selftests/sample-wizard-intent-analysis.json"
require_file "selftests/sample-wizard-intent-ref-analysis.json"
require_file "selftests/sample-wizard-intent-loop.json"
require_file "selftests/sample-wizard-intent-no-workflow.json"
require_file "selftests/sample-worker-result.json"
require_file "selftests/sample-worker-result-multiple-findings.json"
require_file "selftests/sample-worker-result-duplicate-finding.json"
require_file "selftests/sample-verifier-result.json"
require_file "selftests/sample-verifier-result-false-positive.json"
require_file "selftests/sample-verifier-result-conflict.json"
require_file "selftests/sample-verification-pass-with-evidence.json"
require_file "selftests/sample-verification-fail.json"
require_file "selftests/sample-verification-unverified.json"
require_file "scripts/workflow_pattern_compiler.py"
require_file "scripts/workflow_orchestrator.py"
require_file "scripts/workflow_wizard_bridge.py"
require_file "scripts/workflowd.py"
require_file "scripts/auto_agent_driver.py"
require_file "scripts/release_readiness.py"

version="$(tr -d '\r\n' < "$skill_dir/VERSION")"
[[ "$version" == "2.3" ]] || fail "VERSION must be 2.3"

cd "$repo_dir"
python3 scripts/validate_skill_capabilities.py --schema >/dev/null
PYTHONDONTWRITEBYTECODE=1 python3 \
  "$skill_dir/selftests/test_foundation_assignment_protocol.py"

require_contains "SKILL.md" "name: wuyong-workflow-runtime"
require_contains "SKILL.md" "Direct Execution 不要求一次"
require_contains "SKILL.md" "不创建独立 lifecycle"
require_contains "SKILL.md" "admission-before-artifact"
require_contains "SKILL.md" "no-runtime-artifact"
require_contains "SKILL.md" "contract-required"
require_contains "SKILL.md" "full-runtime"
require_contains "SKILL.md" "active_slice_limit: 1"
require_contains "SKILL.md" "wuyong-runtime-foundation.spawn-driver"
require_contains "SKILL.md" "runtime_agent_id|spawn_call_id"
require_contains "SKILL.md" "role checklist"
require_contains "SKILL.md" "delegation_decision: single_agent_fallback"
require_contains "SKILL.md" "real_parallel_required=true"
require_contains "SKILL.md" "started_at"
require_contains "SKILL.md" "minimum_assignment_count: 2"
require_contains "SKILL.md" "single_agent_is_not_real_parallel"
require_contains "references/runtime-contract.md" "execution_time_overlap: true"
require_contains "SKILL.md" "## Bounded Recovery"
require_contains "SKILL.md" "max_iterations: 10"
require_contains "SKILL.md" "same_failure_limit: 3"
require_contains "SKILL.md" "no_progress_limit: 2"
require_contains "SKILL.md" "failure fingerprint"
require_contains "SKILL.md" "unknown-outcome reconciliation"
require_contains "SKILL.md" "evidence links"
require_contains "SKILL.md" "## Resume 与 Evidence"
require_contains "SKILL.md" "partial|blocked|unverified"
require_contains "SKILL.md" "completion_authority: Verification Gate"
require_contains "SKILL.md" "兼容/显式检查，不创建 artifact"
require_contains "references/runtime-contract.md" "Role-only plans, same-session role play"
require_contains "references/runtime-contract.md" "finding_index_path"
require_contains "references/runtime-contract.md" "host_delegation_packet_path"
require_contains "references/runtime-contract.md" "host_delegation_packet_md_path"
require_contains "references/runner-contract.md" "project-local foundation code root"
require_contains "references/runner-contract.md" "output_captured"
require_contains "references/runner-contract.md" "output_truncated"
require_contains "references/runner-contract.md" "oracle_status"
require_contains "references/runner-contract.md" "oracle_type"
require_contains "templates/autonomous-loop-state.schema.json" '"output_captured"'
require_contains "templates/autonomous-loop-state.schema.json" '"output_truncated"'
require_contains "templates/autonomous-loop-state.schema.json" '"oracle_status"'
require_contains "templates/autonomous-loop-state.schema.json" '"oracle_type"'
require_contains "references/workflow-patterns.md" "adversarial-verification"
require_contains "references/workflow-patterns.md" "finding-level verifier"
require_contains "references/workflow-patterns.md" "cross-work-unit"
require_contains "references/workflow-patterns.md" "ref matrix"
require_contains "references/workflow-patterns.md" "loop planner"
require_contains "references/wizard-integration.md" "Managed Workflow modifier"
require_contains "references/wizard-integration.md" "Direct Execution"
require_contains "references/wizard-integration.md" "workflow_wizard_bridge.py"
require_contains "scripts/workflow_pattern_compiler.py" "compile-ref-matrix-analysis"
require_contains "scripts/workflow_pattern_compiler.py" "loop_planner_supported"
require_contains "scripts/workflow_wizard_bridge.py" "classify-route"
require_contains "scripts/workflow_wizard_bridge.py" "recommend-pattern"
require_contains "scripts/workflow_wizard_bridge.py" "build-wizard-route-packet"
require_contains "scripts/workflow_wizard_bridge.py" "prepare-auto-workflow"
require_contains "scripts/workflow_wizard_bridge.py" "start-auto-workflow"
require_contains "scripts/workflow_orchestrator.py" "auto-run"
require_contains "scripts/workflow_orchestrator.py" "start-background-runtime"
require_contains "scripts/workflow_orchestrator.py" "stop-background-runtime"
require_contains "scripts/workflow_orchestrator.py" "background-runtime-status"
require_contains "templates/workflowd-policy.schema.json" "workflowd_enabled"
require_contains "templates/auto-agent-driver-policy.schema.json" "agent_command_templates"
require_contains "scripts/workflow_wizard_bridge.py" "compile-from-wizard"
require_contains "scripts/workflow_wizard_bridge.py" "resume-from-wizard"
require_contains "scripts/workflow_orchestrator.py" "build-ref-matrix"
require_contains "scripts/workflow_orchestrator.py" "synthesize-ref-history"
require_contains "scripts/workflow_orchestrator.py" "initialize-loop"
require_contains "scripts/workflow_orchestrator.py" "plan-next-iteration"
require_contains "scripts/workflow_orchestrator.py" "export-loop-delegation"
require_contains "scripts/workflow_orchestrator.py" "ingest-loop-result"
require_contains "scripts/workflow_orchestrator.py" "evaluate-loop-iteration"
require_contains "scripts/workflow_orchestrator.py" "plan-loop-wait"
require_contains "scripts/workflow_orchestrator.py" "ingest-loop-event"
require_contains "scripts/workflow_orchestrator.py" "loop-status"
require_contains "scripts/workflow_orchestrator.py" "synthesize-loop"
require_contains "scripts/workflow_orchestrator.py" "build-artifact-index"
require_contains "scripts/workflow_orchestrator.py" "audit-workflow"
require_contains "scripts/workflow_orchestrator.py" "export-resume-packet"
require_contains "scripts/workflow_orchestrator.py" "repair-workflow-state"
require_contains "scripts/workflow_orchestrator.py" "export-checkpoint-summary"
require_contains "templates/workflow-runtime-contract.json" "\"canonical_habit_skill\": \"wuyong-habit\""

tmp_root="$(mktemp -d)"
tmp_root="$(cd "$tmp_root" && pwd -P)"
trap 'rm -rf "$tmp_root"' EXIT
refs_plain="$tmp_root/sample-refs.json"
refs_list_plain="$tmp_root/sample-refs-list.json"
contract_plain="$tmp_root/sample-workflow-contract.txt"
work_units_plain="$tmp_root/sample-work-units.txt"
wizard_intent_analysis_ready="$tmp_root/sample-wizard-intent-analysis-ready.json"
cp "$skill_dir/selftests/sample-refs.json" "$refs_plain"
cp "$skill_dir/selftests/sample-refs-list.json" "$refs_list_plain"
cp "$skill_dir/selftests/sample-workflow-contract.json" "$contract_plain"
cp "$skill_dir/selftests/sample-work-units.json" "$work_units_plain"
python3 - "$skill_dir/selftests/sample-wizard-intent-analysis.json" "$work_units_plain" "$wizard_intent_analysis_ready" <<'PY'
import json, sys
intent = json.load(open(sys.argv[1], encoding="utf-8"))
work_units = json.load(open(sys.argv[2], encoding="utf-8"))["work_units"]
intent["materialized_work_units"] = work_units
intent["canonical_habit_resolution"] = {
    "canonical_habit_skill": "wuyong-habit",
    "habit_profile": "full",
}
with open(sys.argv[3], "w", encoding="utf-8") as fh:
    json.dump(intent, fh, ensure_ascii=False, sort_keys=True, indent=2)
    fh.write("\n")
PY

impl="$tmp_root/project"
context_root="$impl/codex_context"
artifact_root="$impl/codex_artifact"
runtime_root="$artifact_root/aiskill-runtime"
mkdir -p "$impl"

python3 "$repo_dir/wuyong-task-wizard/internal-modules/wuyong-runtime-foundation/scripts/init_project_runtime.py" \
  --implementation-root "$impl" \
  --context-root "$context_root" \
  --artifact-root "$artifact_root" \
  --format json >"$tmp_root/foundation-init.json"
runtime_root="$(cd "$runtime_root" && pwd -P)"

orchestrator="$skill_dir/scripts/workflow_orchestrator.py"
compiler="$skill_dir/scripts/workflow_pattern_compiler.py"
wizard_bridge="$skill_dir/scripts/workflow_wizard_bridge.py"
workflowd="$skill_dir/scripts/workflowd.py"
auto_agent_driver="$skill_dir/scripts/auto_agent_driver.py"
contract="$skill_dir/selftests/sample-workflow-contract.json"
slice_contract="$skill_dir/selftests/sample-slice-contract.json"
ref_slice_contract="$skill_dir/selftests/sample-ref-slice-contract.json"
loop_slice_contract="$skill_dir/selftests/sample-loop-slice-contract.json"
wizard_intent_analysis="$skill_dir/selftests/sample-wizard-intent-analysis.json"
wizard_intent_ref="$skill_dir/selftests/sample-wizard-intent-ref-analysis.json"
wizard_intent_loop="$skill_dir/selftests/sample-wizard-intent-loop.json"
wizard_intent_none="$skill_dir/selftests/sample-wizard-intent-no-workflow.json"

ingest_worker_fixture_with_assignment() {
  local workflow_state_path="$1"
  local fixture_result_path="$2"
  local ingest_output_path="$3"
  python3 - "$orchestrator" "$workflow_state_path" "$fixture_result_path" "$ingest_output_path" <<'PY'
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

orchestrator, workflow_state_arg, fixture_result_arg, ingest_output_arg = sys.argv[1:5]
workflow_state = Path(workflow_state_arg).resolve()
fixture_result = Path(fixture_result_arg).resolve()
ingest_output = Path(ingest_output_arg).resolve()


def run_orchestrator(*args):
    proc = subprocess.run(
        [sys.executable, orchestrator, *args, "--format", "json"],
        text=True,
        capture_output=True,
    )
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise SystemExit(
            f"orchestrator returned invalid JSON for {' '.join(args)}: "
            f"returncode={proc.returncode} stdout={proc.stdout!r} stderr={proc.stderr!r}"
        ) from exc
    if proc.returncode != 0 or payload.get("status") == "FAIL":
        raise SystemExit(
            f"orchestrator command failed for {' '.join(args)}: "
            f"returncode={proc.returncode} payload={payload!r} stderr={proc.stderr!r}"
        )
    return payload, proc.stdout


packet, _ = run_orchestrator(
    "export-host-delegation-packet",
    "--workflow-state",
    str(workflow_state),
)
fixture = json.load(open(fixture_result, encoding="utf-8"))
work_unit_id = str(fixture.get("work_unit_id") or "").strip()
matches = [
    item
    for item in packet.get("pending_worker_prompts", [])
    if str(item.get("work_unit_id") or "") == work_unit_id
]
if len(matches) != 1:
    raise SystemExit(
        f"expected exactly one pending assignment for {work_unit_id!r}, found {len(matches)}"
    )
assignment = matches[0]
assignment_id = str(assignment.get("assignment_id") or "").strip()
if not assignment_id:
    raise SystemExit(f"pending assignment for {work_unit_id!r} has no assignment_id")

state = json.load(open(workflow_state, encoding="utf-8"))
workflow_root = Path(state["workflow_root"]).resolve()
runtime_root = Path(state["runtime_root"]).resolve()
result_destination = Path(assignment["result_destination_path"]).resolve()
try:
    result_destination.relative_to(workflow_root)
    result_destination.relative_to(runtime_root)
except ValueError as exc:
    raise SystemExit(
        f"worker fixture result destination escaped the temporary workflow artifact root: "
        f"{result_destination}"
    ) from exc
if result_destination.parent.name != "worker_results" or result_destination.parent.parent.name != "incoming":
    raise SystemExit(f"unexpected worker fixture intake destination: {result_destination}")

for field in (
    "run_id",
    "spawn_request_id",
    "assignment_id",
    "work_unit_id",
    "result_reference",
):
    value = str(assignment.get(field) or "").strip()
    if not value:
        raise SystemExit(
            f"pending assignment for {work_unit_id!r} has no required {field}"
        )
    fixture[field] = value
runtime_agent_id = str(fixture.get("runtime_agent_id") or "").strip()
spawn_call_id = str(fixture.get("spawn_call_id") or "").strip()
if not runtime_agent_id and not spawn_call_id:
    raise SystemExit(
        f"worker fixture for {work_unit_id!r} must provide runtime_agent_id or spawn_call_id"
    )
if runtime_agent_id and spawn_call_id:
    fixture.pop("spawn_call_id", None)
    spawn_call_id = ""
result_destination.parent.mkdir(parents=True, exist_ok=True)
with tempfile.NamedTemporaryFile(
    "w",
    encoding="utf-8",
    dir=result_destination.parent,
    delete=False,
) as fh:
    json.dump(fixture, fh, ensure_ascii=False, sort_keys=True, indent=2)
    fh.write("\n")
    staged_result = Path(fh.name)
os.replace(staged_result, result_destination)

assignment_args = [
    "record-worker-assignment-event",
    "--workflow-state",
    str(workflow_state),
    "--event",
    "dispatched",
    "--work-unit-id",
    work_unit_id,
    "--assignment-id",
    assignment_id,
    "--dispatch-method",
    "spawn_agent",
]
if runtime_agent_id:
    assignment_args.extend(["--runtime-agent-id", runtime_agent_id])
if spawn_call_id:
    assignment_args.extend(["--spawn-call-id", spawn_call_id])
assignment_event, _ = run_orchestrator(*assignment_args)
if assignment_event.get("status") != "assignment_event_recorded":
    raise SystemExit(f"worker fixture dispatch was not recorded: {assignment_event!r}")

ingest_payload, ingest_stdout = run_orchestrator(
    "ingest-worker-result",
    "--workflow-state",
    str(workflow_state),
    "--result",
    str(result_destination),
)
if ingest_payload.get("status") not in {"worker_results_partial", "worker_results_collected"}:
    raise SystemExit(f"unexpected worker fixture intake status: {ingest_payload!r}")
ingest_output.parent.mkdir(parents=True, exist_ok=True)
ingest_output.write_text(ingest_stdout, encoding="utf-8")
PY
}

python3 - "$skill_dir/skill.capability.json" "$compiler" "$orchestrator" "$wizard_bridge" "$workflowd" "$auto_agent_driver" <<'PY'
import json
from pathlib import Path
import subprocess
import sys

capability_path, compiler, orchestrator, wizard_bridge, workflowd, auto_agent_driver = sys.argv[1:7]
capability_file = Path(capability_path).resolve()
runtime = json.load(open(capability_file, encoding="utf-8"))["runtime"]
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
declared_compiler = runtime.get("workflow_pattern_compiler", "")
declared_compiler_path = capability_file.parent.parent / declared_compiler
if not declared_compiler or not declared_compiler_path.exists():
    raise SystemExit(f"workflow_pattern_compiler path declared in metadata but missing: {declared_compiler}")
if declared_compiler_path.resolve() != Path(compiler).resolve():
    raise SystemExit(f"workflow_pattern_compiler metadata path does not match selftest compiler: {declared_compiler}")
compiler_commands = runtime["supported_compiler_commands"]
for command in compiler_commands:
    proc = subprocess.run([sys.executable, compiler, command, "--help"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if proc.returncode != 0:
        raise SystemExit(f"compiler command declared in metadata but missing from CLI: {command}")
declared_orchestrator = runtime.get("workflow_orchestrator", "wuyong-workflow-runtime/scripts/workflow_orchestrator.py")
declared_orchestrator_path = capability_file.parent.parent / declared_orchestrator
if not declared_orchestrator_path.exists():
    raise SystemExit(f"workflow_orchestrator path declared or expected but missing: {declared_orchestrator}")
if declared_orchestrator_path.resolve() != Path(orchestrator).resolve():
    raise SystemExit(f"workflow_orchestrator metadata path does not match selftest orchestrator: {declared_orchestrator}")
commands = runtime["supported_orchestration_commands"]
for command in commands:
    proc = subprocess.run([sys.executable, orchestrator, command, "--help"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if proc.returncode != 0:
        raise SystemExit(f"orchestrator command declared in metadata but missing from CLI: {command}")
declared_bridge = runtime.get("workflow_wizard_bridge", "")
declared_bridge_path = capability_file.parent.parent / declared_bridge
if not declared_bridge or not declared_bridge_path.exists():
    raise SystemExit(f"workflow_wizard_bridge path declared in metadata but missing: {declared_bridge}")
if declared_bridge_path.resolve() != Path(wizard_bridge).resolve():
    raise SystemExit(f"workflow_wizard_bridge metadata path does not match selftest bridge: {declared_bridge}")
bridge_commands = runtime["supported_wizard_bridge_commands"]
for command in bridge_commands:
    proc = subprocess.run([sys.executable, wizard_bridge, command, "--help"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if proc.returncode != 0:
        raise SystemExit(f"wizard bridge command declared in metadata but missing from CLI: {command}")
declared_workflowd = runtime.get("workflowd", "")
declared_workflowd_path = capability_file.parent.parent / declared_workflowd
if not declared_workflowd or not declared_workflowd_path.exists():
    raise SystemExit(f"workflowd path declared in metadata but missing: {declared_workflowd}")
if declared_workflowd_path.resolve() != Path(workflowd).resolve():
    raise SystemExit(f"workflowd metadata path does not match selftest workflowd: {declared_workflowd}")
declared_auto_agent_driver = runtime.get("auto_agent_driver", "")
declared_auto_agent_driver_path = capability_file.parent.parent / declared_auto_agent_driver
if not declared_auto_agent_driver or not declared_auto_agent_driver_path.exists():
    raise SystemExit(f"auto_agent_driver path declared in metadata but missing: {declared_auto_agent_driver}")
if declared_auto_agent_driver_path.resolve() != Path(auto_agent_driver).resolve():
    raise SystemExit(f"auto_agent_driver metadata path does not match selftest driver: {declared_auto_agent_driver}")
for command in ("start", "run-once", "status", "stop", "tick", "attach"):
    proc = subprocess.run([sys.executable, workflowd, command, "--help"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if proc.returncode != 0:
        raise SystemExit(f"workflowd command missing from CLI: {command}")
proc = subprocess.run([sys.executable, auto_agent_driver, "run-prompt", "--help"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
if proc.returncode != 0:
    raise SystemExit("auto_agent_driver run-prompt command missing from CLI")
loop_commands = {
    "initialize-loop",
    "plan-next-iteration",
    "export-loop-delegation",
    "ingest-loop-result",
    "evaluate-loop-iteration",
    "plan-loop-wait",
    "ingest-loop-event",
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
v10_commands = {
    "classify-route",
    "recommend-pattern",
    "build-wizard-route-packet",
    "compile-from-wizard",
    "resume-from-wizard",
}
missing = v10_commands - set(bridge_commands)
if missing:
    raise SystemExit(f"missing v1.0 bridge commands in capability metadata: {sorted(missing)}")
v11_orchestrator_commands = {
    "auto-run",
    "start-background-runtime",
    "stop-background-runtime",
    "background-runtime-status",
}
missing = v11_orchestrator_commands - set(commands)
if missing:
    raise SystemExit(f"missing v1.1 orchestrator commands in capability metadata: {sorted(missing)}")
v11_bridge_commands = {
    "prepare-auto-workflow",
    "start-auto-workflow",
}
missing = v11_bridge_commands - set(bridge_commands)
if missing:
    raise SystemExit(f"missing v1.1 bridge commands in capability metadata: {sorted(missing)}")
current_features = {
    "admission-before-artifact",
    "control-only-no-runtime-artifact",
    "direct-execution-bypasses-workflow-admission",
    "public-workflow-modifier",
    "canonical-habit-profile-authority",
    "implicit-auto-profile-resolution",
    "artifact-root-only",
    "verification-gate-completion-authority",
}
features = set(runtime.get("current_features", []))
missing = current_features - features
if missing:
    raise SystemExit(f"missing current feature markers in capability metadata: {sorted(missing)}")
PY

auto_prompt="$tmp_root/auto-prompt.md"
auto_expected_result="$runtime_root/workflowd/auto-driver-result.json"
mkdir -p "$(dirname "$auto_expected_result")"
printf '%s\n' '# Auto driver selftest prompt' 'Read-only verification prompt.' >"$auto_prompt"
python3 "$auto_agent_driver" run-prompt \
  --prompt "$auto_prompt" \
  --expected-result "$auto_expected_result" \
  --result-schema worker-result \
  --driver dry-run \
  --runtime-root "$runtime_root" \
  --format json >"$tmp_root/auto-driver-dry-run.json"
python3 - "$tmp_root/auto-driver-dry-run.json" "$auto_expected_result" <<'PY'
import json
from pathlib import Path
import sys
data=json.load(open(sys.argv[1]))
assert data["status"] in {"dry_run","would_spawn"}, data
assert data["would_spawn"] is True, data
assert data["verified_completion"] is False, data
assert not Path(sys.argv[2]).exists(), data
PY
python3 "$auto_agent_driver" run-prompt \
  --prompt "$auto_prompt" \
  --expected-result "$auto_expected_result" \
  --result-schema worker-result \
  --driver auto-host-readonly \
  --runtime-root "$runtime_root" \
  --format json >"$tmp_root/auto-driver-host-readonly.json"
python3 - "$tmp_root/auto-driver-host-readonly.json" "$auto_expected_result" <<'PY'
import json
from pathlib import Path
import sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "host_capability_required", data
assert data["verified_completion"] is False, data
assert not Path(sys.argv[2]).exists(), data
PY

python3 "$compiler" list-patterns --format json >"$tmp_root/list-patterns.json"
python3 - "$tmp_root/list-patterns.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
names={item["name"] for item in data["patterns"]}
required={
  "fan-out-and-synthesize",
  "adversarial-verification",
  "generate-and-filter",
  "tournament",
  "loop-until-done-skeleton",
  "commit-range-scan",
  "branch-matrix-scan",
  "diagnose-fix-verify-skeleton",
}
missing=required-names
assert not missing, missing
PY

python3 "$compiler" compile-from-slice \
  --slice-contract "$slice_contract" \
  --pattern fan-out-and-synthesize \
  --workflow-id wf-compiler-fanout \
  --output "$tmp_root/compiled-fanout.json" \
  --format json >"$tmp_root/compile-fanout.json"
python3 "$orchestrator" validate-contract --contract "$tmp_root/compiled-fanout.json" --format json >"$tmp_root/validate-compiled-fanout.json"

python3 "$compiler" compile-from-slice \
  --slice-contract "$slice_contract" \
  --pattern adversarial-verification \
  --workflow-id wf-compiler-adversarial \
  --output "$tmp_root/compiled-adversarial.json" \
  --format json >"$tmp_root/compile-adversarial.json"
python3 "$orchestrator" validate-contract --contract "$tmp_root/compiled-adversarial.json" --format json >"$tmp_root/validate-compiled-adversarial.json"

python3 "$compiler" compile-ref-matrix-analysis \
  --slice-contract "$ref_slice_contract" \
  --refs "$skill_dir/selftests/sample-refs.json" \
  --workflow-id wf-compiler-ref-object \
  --output "$tmp_root/compiled-ref-object.json" \
  --format json >"$tmp_root/compile-ref-object.json"
python3 "$orchestrator" validate-contract --contract "$tmp_root/compiled-ref-object.json" --format json >"$tmp_root/validate-compiled-ref-object.json"

python3 "$compiler" compile-ref-matrix-analysis \
  --slice-contract "$ref_slice_contract" \
  --refs "$skill_dir/selftests/sample-refs-list.json" \
  --workflow-id wf-compiler-ref-list \
  --output "$tmp_root/compiled-ref-list.json" \
  --format json >"$tmp_root/compile-ref-list.json"
python3 "$orchestrator" validate-contract --contract "$tmp_root/compiled-ref-list.json" --format json >"$tmp_root/validate-compiled-ref-list.json"

python3 "$orchestrator" plan --contract "$tmp_root/compiled-ref-object.json" --implementation-root "$impl" --runtime-root "$runtime_root" --format json >"$tmp_root/plan-ref-object.json"
ref_workflow_state="$(python3 - "$tmp_root/plan-ref-object.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["workflow_state"])
PY
)"
ref_workflow_root="$(python3 - "$tmp_root/plan-ref-object.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["workflow_root"])
PY
)"
python3 "$orchestrator" build-ref-matrix --workflow-state "$ref_workflow_state" --format json >"$tmp_root/ref-matrix.json"
require_file_abs "$ref_workflow_root/ref_matrix.json"
require_file_abs "$ref_workflow_root/ref_matrix.md"
grep -Fq "ref-head" "$ref_workflow_root/ref_matrix.json" || fail "ref matrix missing ref data"
grep -Fq "artifact-root-only" "$ref_workflow_root/ref_matrix.md" || fail "ref matrix markdown missing artifact policy"
if grep -Fq "Readonly ref HEAD has a synthetic behavior finding." "$ref_workflow_root/ref_matrix.md"; then
  fail "ref matrix markdown pasted raw worker result"
fi
python3 "$orchestrator" plan-ref-worktrees --workflow-state "$ref_workflow_state" --repo "$repo_dir" --refs "$refs_plain" --format json >"$tmp_root/ref-worktree-plan.json"
require_file_abs "$ref_workflow_root/ref_worktree_plan.json"
require_file_abs "$ref_workflow_root/ref_worktree_plan.md"
if [[ -d "$runtime_root/worktrees" ]] && find "$runtime_root/worktrees" -mindepth 1 -print | grep -q .; then
  fail "plan-ref-worktrees created a worktree"
fi
python3 - "$ref_workflow_root/ref_worktree_plan.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] in {"ref_worktree_plan_ready", "skipped-worktree-git-unavailable"}, data
assert data["creates_worktree"] is False, data
PY
python3 "$orchestrator" build-ref-cache-manifest --workflow-state "$ref_workflow_state" --format json >"$tmp_root/ref-cache-manifest.json"
require_file_abs "$ref_workflow_root/ref_cache_manifest.json"
require_file_abs "$ref_workflow_root/ref_cache_manifest.md"
python3 - "$ref_workflow_root/ref_cache_manifest.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["cache_policy"]["verified_completion_from_cache_allowed"] is False, data
assert data["entries"], data
allowed={"found","not_found","lookup_failed"}
for entry in data["entries"]:
    assert entry.get("lookup_status") in allowed, entry
    assert entry.get("lookup_status") != "", entry
    assert entry.get("verified_completion") is False, entry
PY
if grep -Fq "Synthetic cache payload that must not appear in markdown." "$ref_workflow_root/ref_cache_manifest.md"; then
  fail "ref cache manifest markdown pasted cached result payload"
fi
python3 - "$ref_workflow_root/ref_cache_manifest.json" "$tmp_root/ref-cache-hit-result.json" <<'PY'
import json,sys
from pathlib import Path

data=json.load(open(sys.argv[1]))
entry=data["entries"][0]
payload={
  "cache_key": entry["cache_key"],
  "run_id": data["run_id"],
  "runtime_agent_id": "agent-cache-synthetic",
  "work_unit_id": entry["work_unit_id"],
  "assignment_id": "assignment-cache-synthetic",
  "result_reference": str(Path(sys.argv[2]).resolve()),
  "scope": entry["ref_id"],
  "status": "done",
  "one_line_result": "Synthetic cache payload that must not appear in markdown.",
  "evidence_links": ["ARTIFACT_ROOT/aiskill-runtime/runs/synthetic/evidence/cache-hit.json"],
}
json.dump(payload, open(sys.argv[2],"w"), ensure_ascii=False, sort_keys=True, indent=2)
PY
python3 "$context_root/wuyong-runtime-foundation/foundationctl.py" --runtime-root "$runtime_root" cache store --result "$tmp_root/ref-cache-hit-result.json" --format json >"$tmp_root/ref-cache-store.json"
python3 - \
  "$context_root/wuyong-runtime-foundation/foundationctl.py" \
  "$runtime_root" \
  "$tmp_root/ref-cache-hit-result.json" \
  "$tmp_root/ref-cache-store.json" \
  "$tmp_root/ref-cache-lookup.json" <<'PY'
import json
from pathlib import Path
import subprocess
import sys

foundationctl, runtime_root, result_path, store_path, lookup_path = sys.argv[1:6]
expected = json.load(open(result_path, encoding="utf-8"))
stored = json.load(open(store_path, encoding="utf-8"))
assert stored["status"] == "stored", stored
assert stored["cache_key"] == expected["cache_key"], stored
assert stored["verified_completion"] is False, stored
proc = subprocess.run(
    [
        sys.executable,
        foundationctl,
        "--runtime-root",
        runtime_root,
        "cache",
        "lookup",
        "--cache-key",
        expected["cache_key"],
        "--format",
        "json",
    ],
    text=True,
    capture_output=True,
)
assert proc.returncode == 0, (proc.returncode, proc.stdout, proc.stderr)
lookup = json.loads(proc.stdout)
assert lookup["status"] == "found", lookup
assert lookup["verified_completion"] is False, lookup
for field in (
    "run_id",
    "work_unit_id",
    "assignment_id",
    "result_reference",
):
    assert lookup["result"][field] == expected[field], (field, lookup)
Path(lookup_path).write_text(proc.stdout, encoding="utf-8")
PY
python3 "$orchestrator" build-ref-cache-manifest --workflow-state "$ref_workflow_state" --format json >"$tmp_root/ref-cache-manifest-after-store.json"
python3 - "$ref_workflow_root/ref_cache_manifest.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert any(entry.get("lookup_status") == "found" for entry in data["entries"]), data
for entry in data["entries"]:
    assert entry.get("lookup_status") in {"found","not_found","lookup_failed"}, entry
    assert entry.get("verified_completion") is False, entry
assert data["cache_policy"]["cache_result_is_evidence_input_only"] is True, data
PY
if grep -Fq "Synthetic cache payload that must not appear in markdown." "$ref_workflow_root/ref_cache_manifest.md"; then
  fail "ref cache manifest markdown pasted cached result payload after cache hit"
fi
grep -Fq "Cache hits are evidence inputs only" "$ref_workflow_root/ref_cache_manifest.md" || fail "ref cache manifest markdown missing cache evidence policy"
python3 "$orchestrator" emit-worker-prompts --workflow-state "$ref_workflow_state" --format json >"$tmp_root/emit-ref-workers.json"
python3 "$orchestrator" export-host-delegation-packet --workflow-state "$ref_workflow_state" --format json >"$tmp_root/ref-host-packet.json"
require_file_abs "$ref_workflow_root/host_delegation_packet.json"
require_file_abs "$ref_workflow_root/host_delegation_packet.md"
python3 - "$ref_workflow_root/host_delegation_packet.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["ref_matrix_path"], data
assert data["ref_cache_manifest_path"], data
assert data["host_policy"]["worktree_decision_deferred"] is True, data
assert data["pending_worker_prompts"][0]["role"] == "readonly-ref-analyzer", data
PY
ref_feature_fixture="$ref_workflow_root/incoming/fixture_sources/ref-feature-example.json"
python3 - "$skill_dir/selftests/sample-ref-result.json" "$ref_workflow_root/host_delegation_packet.json" "$ref_feature_fixture" <<'PY'
import json
from pathlib import Path
import sys

source_path, packet_path, output_path = map(Path, sys.argv[1:4])
payload = json.load(open(source_path, encoding="utf-8"))
packet = json.load(open(packet_path, encoding="utf-8"))
source_work_unit_id = str(payload.get("work_unit_id") or "")
targets = [
    item
    for item in packet.get("pending_worker_prompts", [])
    if str(item.get("work_unit_id") or "") != source_work_unit_id
]
if len(targets) != 1:
    raise SystemExit(f"expected one additional readonly ref fixture target, found {len(targets)}")
target = targets[0]
ref_id = str(target.get("ref_id") or "ref-feature-example")
source_ref = str(target.get("source_ref") or target.get("scope") or ref_id)
evidence_link = f"ARTIFACT_ROOT/aiskill-runtime/runs/synthetic/evidence/{ref_id}.json"
payload.update(
    {
        "behavior_observations": [],
        "commit_sha": "",
        "evidence_links": [evidence_link],
        "findings": [],
        "one_line_result": f"Analyzed readonly ref {source_ref}.",
        "ref": source_ref,
        "ref_id": ref_id,
        "role": str(target.get("role") or "readonly-ref-analyzer"),
        "runtime_agent_id": f"agent-{ref_id}",
        "scope": str(target.get("scope") or source_ref),
        "work_unit_id": str(target["work_unit_id"]),
    }
)
output_path.parent.mkdir(parents=True, exist_ok=True)
with open(output_path, "w", encoding="utf-8") as fh:
    json.dump(payload, fh, ensure_ascii=False, sort_keys=True, indent=2)
    fh.write("\n")
PY
ingest_worker_fixture_with_assignment "$ref_workflow_state" "$skill_dir/selftests/sample-ref-result.json" "$tmp_root/ingest-ref-worker.json"
ingest_worker_fixture_with_assignment "$ref_workflow_state" "$ref_feature_fixture" "$tmp_root/ingest-ref-feature-worker.json"
python3 "$orchestrator" build-finding-index --workflow-state "$ref_workflow_state" --format json >"$tmp_root/ref-finding-index.json"
python3 "$orchestrator" build-verifier-wave --workflow-state "$ref_workflow_state" --format json >"$tmp_root/ref-verifier-wave.json"
python3 "$orchestrator" synthesize-ref-history --workflow-state "$ref_workflow_state" --format json >"$tmp_root/ref-history-synthesis.json"
require_file_abs "$ref_workflow_root/ref_history_synthesis.json"
require_file_abs "$ref_workflow_root/ref_history_synthesis.md"
python3 - "$ref_workflow_root/ref_history_synthesis.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "ref_history_synthesized", data
assert "behavior_timeline" in data, data
assert data["completion_decision_candidate"] != "done", data
PY
python3 "$orchestrator" closeout --workflow-state "$ref_workflow_state" --verification-result "$skill_dir/selftests/sample-verification-unverified.json" --format json >"$tmp_root/ref-closeout-unverified.json"
python3 - "$ref_workflow_root/closeout.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] != "closed_done", data
assert data["ref_history_synthesis_path"], data
PY
python3 "$orchestrator" build-artifact-index --workflow-state "$ref_workflow_state" --format json >"$tmp_root/ref-artifact-index.json"
python3 "$orchestrator" audit-workflow --workflow-state "$ref_workflow_state" --format json >"$tmp_root/ref-workflow-audit.json"
python3 "$orchestrator" export-resume-packet --workflow-state "$ref_workflow_state" --format json >"$tmp_root/ref-resume-packet.json"
require_file_abs "$ref_workflow_root/artifact_index.json"
require_file_abs "$ref_workflow_root/artifact_index.md"
require_file_abs "$ref_workflow_root/workflow_audit.json"
require_file_abs "$ref_workflow_root/workflow_audit.md"
require_file_abs "$ref_workflow_root/resume_packet.json"
require_file_abs "$ref_workflow_root/resume_packet.md"
python3 - "$ref_workflow_root/resume_packet.json" "$ref_workflow_root/artifact_index.json" <<'PY'
import json,sys
resume=json.load(open(sys.argv[1]))
artifact=json.load(open(sys.argv[2]))
assert resume["execution_claim"] == "not_executed", resume
assert resume["artifact_index_path"], resume
assert any(item["kind"] == "ref_matrix" for item in artifact["artifacts"]), artifact
PY

python3 "$compiler" compile-from-slice \
  --slice-contract "$loop_slice_contract" \
  --pattern loop-until-done-skeleton \
  --workflow-id wf-compiler-loop \
  --output "$tmp_root/compiled-loop.json" \
  --max-iterations 2 \
  --format json >"$tmp_root/compile-loop.json"
python3 "$orchestrator" validate-contract --contract "$tmp_root/compiled-loop.json" --format json >"$tmp_root/validate-compiled-loop.json"
python3 - "$tmp_root/compiled-loop.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
policy=data["loop_policy"]
plan=data["pattern_plan"]
assert data["pattern"] == "loop-until-done-skeleton", data
assert policy["enabled"] is True, policy
assert policy["max_iterations"] == 2, policy
assert policy["automatic_execution"] is False, policy
assert policy["host_mediated_only"] is True, policy
assert policy["verification_gate_required_for_done"] is True, policy
assert plan["automatic_loop_execution"] is False, plan
assert plan["loop_planner_supported"] is True, plan
assert plan["host_mediated_loop_only"] is True, plan
PY
python3 "$orchestrator" plan --contract "$tmp_root/compiled-loop.json" --implementation-root "$impl" --runtime-root "$runtime_root" --format json >"$tmp_root/plan-loop.json"
loop_workflow_state="$(python3 - "$tmp_root/plan-loop.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["workflow_state"])
PY
)"
loop_workflow_root="$(python3 - "$tmp_root/plan-loop.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["workflow_root"])
PY
)"
python3 "$orchestrator" initialize-loop --workflow-state "$loop_workflow_state" --format json >"$tmp_root/loop-initialize.json"
require_file_abs "$loop_workflow_root/loop_state.json"
require_file_abs "$loop_workflow_root/loop_state.md"
python3 "$orchestrator" next-action --workflow-state "$loop_workflow_state" --format json >"$tmp_root/loop-next-action-initialized.json"
python3 - "$tmp_root/loop-next-action-initialized.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["next_action"] == "plan-next-iteration", data
assert "plan-next-iteration" in data["recommended_command"], data
PY
python3 "$orchestrator" loop-status --workflow-state "$loop_workflow_state" --format json >"$tmp_root/loop-status-initial.json"
python3 - "$tmp_root/loop-status-initial.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "loop_status", data
assert data["next_action"] == "plan-next-iteration", data
assert data["max_iterations"] == 2, data
PY
python3 "$orchestrator" plan-next-iteration --workflow-state "$loop_workflow_state" --format json >"$tmp_root/loop-plan-iter-001.json"
python3 - "$tmp_root/loop-plan-iter-001.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "loop_iteration_planned", data
assert data["iteration_id"] == "iter-001", data
PY
require_file_abs "$loop_workflow_root/loop/iter-001/iteration_plan.json"
require_file_abs "$loop_workflow_root/loop/iter-001/iteration_plan.md"
python3 "$orchestrator" export-loop-delegation --workflow-state "$loop_workflow_state" --iteration-id iter-001 --format json >"$tmp_root/loop-delegation-iter-001.json"
require_file_abs "$loop_workflow_root/loop/iter-001/loop_delegation_packet.json"
require_file_abs "$loop_workflow_root/loop/iter-001/loop_delegation_packet.md"
grep -Fq "artifact-root-only" "$loop_workflow_root/loop/iter-001/loop_delegation_packet.md" || fail "loop delegation markdown missing artifact policy"
grep -Fq "ingest-loop-result" "$loop_workflow_root/loop/iter-001/loop_delegation_packet.md" || fail "loop delegation markdown missing ingest command"
if grep -Fq "Return loop-iteration-result JSON" "$loop_workflow_root/loop/iter-001/loop_delegation_packet.md"; then
  fail "loop delegation markdown pasted prompt body"
fi
if grep -Fq "Iteration should continue." "$loop_workflow_root/loop/iter-001/loop_delegation_packet.md"; then
  fail "loop delegation markdown pasted raw loop result"
fi
python3 "$orchestrator" ingest-loop-result --workflow-state "$loop_workflow_state" --iteration-id iter-001 --result "$skill_dir/selftests/sample-loop-iteration-result-continue.json" --format json >"$tmp_root/loop-ingest-iter-001.json"
python3 "$orchestrator" evaluate-loop-iteration --workflow-state "$loop_workflow_state" --iteration-id iter-001 --format json >"$tmp_root/loop-evaluate-iter-001.json"
require_file_abs "$loop_workflow_root/loop/iter-001/iteration_finding_index.json"
require_file_abs "$loop_workflow_root/loop/iter-001/iteration_evidence_ledger.json"
require_file_abs "$loop_workflow_root/loop/iter-001/iteration_conflict_matrix.json"
require_file_abs "$loop_workflow_root/loop/iter-001/iteration_evaluation.md"
python3 - "$tmp_root/loop-evaluate-iter-001.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "loop_iteration_evaluated", data
assert data["decision"] == "continue", data
assert data["next_action"] == "plan-next-iteration", data
PY
python3 "$orchestrator" plan-next-iteration --workflow-state "$loop_workflow_state" --format json >"$tmp_root/loop-plan-iter-002.json"
python3 - "$tmp_root/loop-plan-iter-002.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "loop_iteration_planned", data
assert data["iteration_id"] == "iter-002", data
PY
python3 "$orchestrator" export-loop-delegation --workflow-state "$loop_workflow_state" --iteration-id iter-002 --format json >"$tmp_root/loop-delegation-iter-002.json"
require_file_abs "$loop_workflow_root/loop/iter-002/loop_delegation_packet.json"
require_file_abs "$loop_workflow_root/loop/iter-002/loop_delegation_packet.md"
python3 "$orchestrator" ingest-loop-result --workflow-state "$loop_workflow_state" --iteration-id iter-002 --result "$skill_dir/selftests/sample-loop-iteration-result-stop.json" --format json >"$tmp_root/loop-ingest-iter-002.json"
python3 "$orchestrator" evaluate-loop-iteration --workflow-state "$loop_workflow_state" --iteration-id iter-002 --format json >"$tmp_root/loop-evaluate-iter-002.json"
python3 - "$tmp_root/loop-evaluate-iter-002.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "loop_iteration_evaluated", data
assert data["decision"] in {"stop", "max_iterations"}, data
assert data["next_action"] == "synthesize-loop", data
PY
python3 "$orchestrator" synthesize-loop --workflow-state "$loop_workflow_state" --format json >"$tmp_root/loop-synthesize.json"
require_file_abs "$loop_workflow_root/loop_summary.json"
require_file_abs "$loop_workflow_root/loop_summary.md"
python3 - "$loop_workflow_root/loop_summary.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "loop_synthesized", data
assert data["iteration_count"] == 2, data
assert data["completion_decision_candidate"] != "done", data
assert data["loop_stop_is_workflow_done"] is False, data
PY
python3 "$orchestrator" closeout --workflow-state "$loop_workflow_state" --verification-result "$skill_dir/selftests/sample-loop-verification-unverified.json" --format json >"$tmp_root/loop-closeout-unverified.json"
python3 - "$loop_workflow_root/closeout.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] != "closed_done", data
assert data["loop_summary_path"], data
PY
python3 "$orchestrator" build-artifact-index --workflow-state "$loop_workflow_state" --format json >"$tmp_root/loop-artifact-index.json"
python3 "$orchestrator" audit-workflow --workflow-state "$loop_workflow_state" --format json >"$tmp_root/loop-workflow-audit.json"
python3 "$orchestrator" export-resume-packet --workflow-state "$loop_workflow_state" --format json >"$tmp_root/loop-resume-packet.json"
python3 "$orchestrator" export-checkpoint-summary --workflow-state "$loop_workflow_state" --format json >"$tmp_root/loop-checkpoint-summary.json"
require_file_abs "$loop_workflow_root/artifact_index.json"
require_file_abs "$loop_workflow_root/artifact_index.md"
require_file_abs "$loop_workflow_root/workflow_audit.json"
require_file_abs "$loop_workflow_root/workflow_audit.md"
require_file_abs "$loop_workflow_root/resume_packet.json"
require_file_abs "$loop_workflow_root/resume_packet.md"
require_file_abs "$loop_workflow_root/checkpoint_summary.json"
require_file_abs "$loop_workflow_root/checkpoint_summary.md"
python3 - "$loop_workflow_root/resume_packet.json" "$loop_workflow_root/artifact_index.json" "$loop_workflow_root/checkpoint_summary.json" <<'PY'
import json,sys
resume=json.load(open(sys.argv[1]))
artifact=json.load(open(sys.argv[2]))
checkpoint=json.load(open(sys.argv[3]))
assert resume["execution_claim"] == "not_executed", resume
assert resume["loop_state_path"], resume
assert any(item["kind"] == "loop_state" for item in artifact["artifacts"]), artifact
assert any(item["kind"] == "loop_summary" for item in artifact["artifacts"]), artifact
assert checkpoint["checkpoint_is_verification_gate"] is False, checkpoint
PY

python3 "$compiler" compile-from-work-units \
  --slice-contract "$slice_contract" \
  --work-units "$work_units_plain" \
  --pattern fan-out-and-synthesize \
  --workflow-id wf-compiler-work-units \
  --output "$tmp_root/compiled-work-units.json" \
  --format json >"$tmp_root/compile-work-units.json"
python3 "$orchestrator" validate-contract --contract "$tmp_root/compiled-work-units.json" --format json >"$tmp_root/validate-compiled-work-units.json"
python3 - "$work_units_plain" "$tmp_root/executable-work-units.json" "$tmp_root/runtime-execution-artifacts" "$impl" <<'PY'
import json, sys
source = sys.argv[1]
target = sys.argv[2]
artifact_root = sys.argv[3]
implementation_root = sys.argv[4]
payload = json.load(open(source, encoding="utf-8"))
payload["executable_work_units"] = [
    {
        "id": "exec-selftest-command",
        "work_unit_id": "exec-selftest-command",
        "planner_source_work_unit_id": payload["work_units"][0]["work_unit_id"],
        "action": "execute_command",
        "target": "local-process",
        "params": {
            "command": ["python3", "-c", "print('workflow executable materializer')"],
            "artifact_root": artifact_root,
            "implementation_root": implementation_root,
        },
    }
]
with open(target, "w", encoding="utf-8") as fh:
    json.dump(payload, fh, ensure_ascii=False, sort_keys=True, indent=2)
    fh.write("\n")
PY
python3 "$compiler" compile-from-work-units \
  --slice-contract "$slice_contract" \
  --work-units "$tmp_root/executable-work-units.json" \
  --pattern fan-out-and-synthesize \
  --workflow-id wf-compiler-executable-work-units \
  --output "$tmp_root/compiled-executable-work-units.json" \
  --format json >"$tmp_root/compile-executable-work-units.json"
python3 "$orchestrator" validate-contract --contract "$tmp_root/compiled-executable-work-units.json" --format json >"$tmp_root/validate-compiled-executable-work-units.json"
python3 - "$tmp_root/compiled-executable-work-units.json" <<'PY'
import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
layer = data["runtime_execution_layer"]
assert data["planner_work_unit_count"] == len(data["planner_work_units"]), data
assert data["executable_work_unit_count"] == 1, data
assert len(data["executable_work_units"]) == 1, data
assert layer["status"] == "ready", layer
assert layer["executable_work_unit_count"] == 1, layer
assert layer["executable_work_unit_ids"] == ["exec-selftest-command"], layer
assert data["executable_work_units"][0]["execution_claim"] == "not_executed", data
PY

python3 "$orchestrator" validate-contract --contract "$contract" --format json >"$tmp_root/validate.json"
python3 "$orchestrator" plan --contract "$contract" --implementation-root "$impl" --runtime-root "$runtime_root" --format json >"$tmp_root/plan.json"
workflow_state="$(python3 - "$tmp_root/plan.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["workflow_state"])
PY
)"
workflow_root="$(python3 - "$tmp_root/plan.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["workflow_root"])
PY
)"
workflow_root="$(cd "$workflow_root" && pwd -P)"
run_id="$(python3 - "$tmp_root/plan.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["run_id"])
PY
)"

case "$workflow_root" in
  "$runtime_root"/runs/"$run_id"/workflows/wf-selftest) ;;
  *) fail "workflow root not under runtime runs path: $workflow_root" ;;
esac

python3 "$orchestrator" emit-worker-prompts --workflow-state "$workflow_state" --format json >"$tmp_root/emit-workers.json"
python3 "$orchestrator" status --workflow-state "$workflow_state" --format json >"$tmp_root/status-workers.json"
python3 "$orchestrator" next-action --workflow-state "$workflow_state" --format json >"$tmp_root/next-action-workers.json"
python3 "$orchestrator" export-result-intake-manifest --workflow-state "$workflow_state" --format json >"$tmp_root/intake-workers.json"
python3 "$orchestrator" export-host-delegation-packet --workflow-state "$workflow_state" --format json >"$tmp_root/host-packet-workers.json"
python3 "$orchestrator" status --workflow-state "$workflow_state" --format json >"$tmp_root/status-workers-after-export.json"
python3 "$orchestrator" next-action --workflow-state "$workflow_state" --format json >"$tmp_root/next-action-workers-after-export.json"
require_file_abs "$workflow_root/result_intake_manifest.json"
require_file_abs "$workflow_root/result_intake_manifest.md"
require_file_abs "$workflow_root/host_delegation_packet.json"
require_file_abs "$workflow_root/host_delegation_packet.md"
grep -Fq "artifact-root-only" "$workflow_root/result_intake_manifest.md" || fail "result intake markdown missing artifact policy"
grep -Fq "artifact-root-only" "$workflow_root/host_delegation_packet.md" || fail "host packet markdown missing artifact policy"
grep -Fq "ingest" "$workflow_root/result_intake_manifest.md" || fail "result intake markdown missing ingest command"
grep -Fq "ingest" "$workflow_root/host_delegation_packet.md" || fail "host packet markdown missing ingest command"
if grep -Fq "## Required Finding Schema" "$workflow_root/host_delegation_packet.md"; then
  fail "host packet markdown pasted worker prompt body"
fi
if grep -Fq "## Required Challenges" "$workflow_root/host_delegation_packet.md"; then
  fail "host packet markdown pasted verifier prompt body"
fi
if grep -Fq "Sample readonly finding for workflow selftest." "$workflow_root/result_intake_manifest.md"; then
  fail "result intake markdown pasted raw worker finding summary"
fi
python3 - "$tmp_root/status-workers-after-export.json" "$tmp_root/next-action-workers-after-export.json" "$workflow_root/result_intake_manifest.json" "$workflow_root/host_delegation_packet.json" <<'PY'
import json,sys
status=json.load(open(sys.argv[1]))
action=json.load(open(sys.argv[2]))
manifest=json.load(open(sys.argv[3]))
packet=json.load(open(sys.argv[4]))
assert status["next_action"] == "host_delegate_workers", status
assert action["next_action"] == "host_delegate_workers", action
assert action["recommended_command"], action
assert status["result_intake_manifest_md_path"], status
assert status["host_delegation_packet_md_path"], status
assert manifest["pending_worker_results"], manifest
assert manifest["result_intake_manifest_md_path"], manifest
assert "runtime_agent_id or spawn_call_id" in manifest["worker_required_fields"], manifest
assert packet["execution_claim"] == "not_executed", packet
assert packet["host_delegation_packet_md_path"], packet
assert packet["result_intake_manifest_md_path"], packet
assert packet["pending_worker_prompts"], packet
assert packet["host_policy"]["external_agent_driver_enabled"] is False, packet
assert packet["host_policy"]["worker_commit_allowed"] is False, packet
assert "ingest-worker-result" in packet["pending_worker_prompts"][0]["ingest_command"], packet
PY

ingest_worker_fixture_with_assignment "$workflow_state" "$skill_dir/selftests/sample-worker-result-multiple-findings.json" "$tmp_root/ingest-worker-multiple.json"
ingest_worker_fixture_with_assignment "$workflow_state" "$skill_dir/selftests/sample-worker-result-duplicate-finding.json" "$tmp_root/ingest-worker-duplicate.json"
python3 "$orchestrator" build-finding-index --workflow-state "$workflow_state" --format json >"$tmp_root/finding-index.json"
require_file_abs "$workflow_root/finding_index.json"
python3 - "$workflow_root/finding_index.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
groups=data["dedupe_groups"]
assert groups, data
assert data["finding_dedupe_policy"]["mode"] == "cross-work-unit", data
assert data["finding_dedupe_policy"]["include_work_unit_id"] is False, data
assert any(len(ids) > 1 for ids in groups.values()), groups
assert "finding-security-1" in data["findings"], data
PY
python3 "$orchestrator" build-verifier-wave --workflow-state "$workflow_state" --format json >"$tmp_root/verifier-wave.json"
require_file_abs "$workflow_root/verifier_targets.json"
require_file_abs "$workflow_root/verifier_prompts/finding-docs-1.md"
require_file_abs "$workflow_root/verifier_prompts/finding-security-1.md"
require_file_abs "$workflow_root/verifier_prompts/finding-tests-duplicate.md"
grep -Fq "finding_id: finding-docs-1" "$workflow_root/verifier_prompts/finding-docs-1.md" || fail "verifier prompt is not finding-level"
grep -Fq "target_work_unit_id: wu-read-docs" "$workflow_root/verifier_prompts/finding-docs-1.md" || fail "verifier prompt missing target work unit"
python3 "$orchestrator" status --workflow-state "$workflow_state" --format json >"$tmp_root/status-verifiers.json"
python3 "$orchestrator" next-action --workflow-state "$workflow_state" --format json >"$tmp_root/next-action-verifiers.json"
python3 "$orchestrator" export-result-intake-manifest --workflow-state "$workflow_state" --format json >"$tmp_root/intake-verifiers.json"
python3 "$orchestrator" export-host-delegation-packet --workflow-state "$workflow_state" --format json >"$tmp_root/host-packet-verifiers.json"
require_file_abs "$workflow_root/result_intake_manifest.md"
require_file_abs "$workflow_root/host_delegation_packet.md"
if grep -Fq "## Required Finding Schema" "$workflow_root/host_delegation_packet.md"; then
  fail "host packet markdown pasted worker prompt body after verifier wave"
fi
if grep -Fq "## Required Challenges" "$workflow_root/host_delegation_packet.md"; then
  fail "host packet markdown pasted verifier prompt body after verifier wave"
fi
python3 - "$tmp_root/status-verifiers.json" "$tmp_root/next-action-verifiers.json" "$workflow_root/result_intake_manifest.json" "$workflow_root/host_delegation_packet.json" <<'PY'
import json,sys
status=json.load(open(sys.argv[1]))
action=json.load(open(sys.argv[2]))
manifest=json.load(open(sys.argv[3]))
packet=json.load(open(sys.argv[4]))
assert status["next_action"] == "host_delegate_verifiers", status
assert action["next_action"] == "host_delegate_verifiers", action
assert action["recommended_command"], action
assert manifest["pending_verifier_results"], manifest
assert manifest["result_intake_manifest_md_path"], manifest
assert "target_finding_id unless target_scope=work_unit_summary" in manifest["verifier_required_fields"], manifest
assert packet["pending_verifier_prompts"], packet
assert packet["host_delegation_packet_md_path"], packet
assert packet["result_intake_manifest_md_path"], packet
assert packet["pending_verifier_prompts"][0]["target_finding_id"], packet
assert "ingest-verifier-result" in packet["pending_verifier_prompts"][0]["ingest_command"], packet
PY
python3 "$orchestrator" ingest-verifier-result --workflow-state "$workflow_state" --result "$skill_dir/selftests/sample-verifier-result.json" --format json >"$tmp_root/ingest-verifier.json"
python3 "$orchestrator" ingest-verifier-result --workflow-state "$workflow_state" --result "$skill_dir/selftests/sample-verifier-result-false-positive.json" --format json >"$tmp_root/ingest-verifier-false-positive.json"
python3 "$orchestrator" ingest-verifier-result --workflow-state "$workflow_state" --result "$skill_dir/selftests/sample-verifier-result-conflict.json" --format json >"$tmp_root/ingest-verifier-conflict.json"
python3 "$orchestrator" build-evidence-ledger --workflow-state "$workflow_state" --format json >"$tmp_root/evidence-ledger.json"
python3 "$orchestrator" build-conflict-matrix --workflow-state "$workflow_state" --format json >"$tmp_root/conflict-matrix.json"
require_file_abs "$workflow_root/evidence_ledger.json"
require_file_abs "$workflow_root/conflict_matrix.json"
python3 "$orchestrator" synthesize --workflow-state "$workflow_state" --format json >"$tmp_root/synthesize.json"
require_file_abs "$workflow_root/finding_gate.json"
python3 - "$workflow_root/synthesis.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert "finding_summary" in data, data
assert data["rejected_false_positives"], data
assert data["unresolved_conflicts"], data
assert data["completion_decision_candidate"] != "done", data
PY
python3 "$orchestrator" build-artifact-index --workflow-state "$workflow_state" --format json >"$tmp_root/artifact-index.json"
python3 "$orchestrator" audit-workflow --workflow-state "$workflow_state" --format json >"$tmp_root/workflow-audit.json"
python3 "$orchestrator" export-resume-packet --workflow-state "$workflow_state" --format json >"$tmp_root/resume-packet.json"
python3 "$orchestrator" repair-workflow-state --workflow-state "$workflow_state" --mode dry-run --format json >"$tmp_root/repair-dry-run.json"
python3 "$orchestrator" export-checkpoint-summary --workflow-state "$workflow_state" --format json >"$tmp_root/checkpoint-summary.json"
require_file_abs "$workflow_root/artifact_index.json"
require_file_abs "$workflow_root/artifact_index.md"
require_file_abs "$workflow_root/workflow_audit.json"
require_file_abs "$workflow_root/workflow_audit.md"
require_file_abs "$workflow_root/resume_packet.json"
require_file_abs "$workflow_root/resume_packet.md"
require_file_abs "$workflow_root/checkpoint_summary.json"
require_file_abs "$workflow_root/checkpoint_summary.md"
python3 - "$workflow_root/artifact_index.json" "$workflow_root/workflow_audit.json" "$workflow_root/resume_packet.json" "$tmp_root/repair-dry-run.json" "$workflow_root/checkpoint_summary.json" <<'PY'
import json,sys
artifact=json.load(open(sys.argv[1]))
audit=json.load(open(sys.argv[2]))
resume=json.load(open(sys.argv[3]))
repair=json.load(open(sys.argv[4]))
checkpoint=json.load(open(sys.argv[5]))
by_rel={item["relative_path"]: item for item in artifact["artifacts"]}
assert "contract.json" in by_rel, artifact
assert "workflow-state.json" in by_rel, artifact
assert by_rel["contract.json"]["raw_payload"] is False, by_rel["contract.json"]
assert by_rel["workflow-state.json"]["raw_payload"] is False, by_rel["workflow-state.json"]
assert resume["execution_claim"] == "not_executed", resume
assert resume["raw_evidence_policy"] == "artifact-root-only", resume
assert audit["audit_status"] in {"clean","warnings","blocked"}, audit
assert repair["state_written"] is False, repair
assert checkpoint["checkpoint_is_verification_gate"] is False, checkpoint
PY
python3 "$wizard_bridge" classify-route \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_analysis" \
  --format json >"$tmp_root/wizard-classify-analysis.json"
python3 - "$tmp_root/wizard-classify-analysis.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "workflow_route_classified", data
assert data["selected_menu_branch"] in {"1","2","3","4","5","6"}, data
assert data["branch_inference_status"] in {"explicit","inferred_from_task_kind","defaulted_unknown_to_takeover"}, data
record=data["wizard_next_action_record"]
assert record["kind"] in {"continue_without_workflow","compile_workflow_contract","blocked"}, record
assert record["executes_workflow"] is False, record
assert record["spawns_agents"] is False, record
assert data["execution_claim"] == "not_executed", data
assert data["route_recommendation"] == "use-workflow", data
PY
python3 - "$tmp_root/wizard-intent-unknown.json" <<'PY'
import json,sys
payload={
  "canonical_habit_resolution": {
    "canonical_habit_skill": "wuyong-habit",
    "habit_profile": "full"
  },
  "has_materialized_work_units": False,
  "has_refs": False,
  "preferred_pattern": "",
  "readonly": True,
  "risk_level": "low",
  "task_kind": "unknown",
  "user_requested_loop": False,
  "user_requested_ref_analysis": False,
  "user_requested_tournament": False,
  "user_requested_ultra": False,
  "user_requested_verification": False,
  "user_requested_workflow": False,
}
json.dump(payload, open(sys.argv[1], "w"), ensure_ascii=False, sort_keys=True, indent=2)
PY
python3 "$wizard_bridge" classify-route \
  --slice-contract "$slice_contract" \
  --intent "$tmp_root/wizard-intent-unknown.json" \
  --format json >"$tmp_root/wizard-classify-unknown.json"
python3 - "$tmp_root/wizard-classify-unknown.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "workflow_route_classified", data
assert data["selected_menu_branch"] in {"1","2","3","4","5","6"}, data
assert data["selected_menu_branch"] == "6", data
assert data["branch_inference_status"] == "defaulted_unknown_to_takeover", data
assert data["execution_claim"] == "not_executed", data
assert data["wizard_next_action_record"]["executes_workflow"] is False, data
assert data["warnings"], data
PY
python3 "$wizard_bridge" recommend-pattern --slice-contract "$slice_contract" --intent "$wizard_intent_analysis" --format json >"$tmp_root/wizard-recommend-analysis.json"
python3 "$wizard_bridge" recommend-pattern --slice-contract "$ref_slice_contract" --intent "$wizard_intent_ref" --format json >"$tmp_root/wizard-recommend-ref.json"
python3 "$wizard_bridge" recommend-pattern --slice-contract "$loop_slice_contract" --intent "$wizard_intent_loop" --format json >"$tmp_root/wizard-recommend-loop.json"
python3 "$wizard_bridge" recommend-pattern --slice-contract "$slice_contract" --intent "$wizard_intent_none" --format json >"$tmp_root/wizard-recommend-none.json"
python3 - "$tmp_root/wizard-recommend-analysis.json" "$tmp_root/wizard-recommend-ref.json" "$tmp_root/wizard-recommend-loop.json" "$tmp_root/wizard-recommend-none.json" <<'PY'
import json,sys
analysis=json.load(open(sys.argv[1]))
ref=json.load(open(sys.argv[2]))
loop=json.load(open(sys.argv[3]))
none=json.load(open(sys.argv[4]))
assert analysis["pattern"] in {"fan-out-and-synthesize","adversarial-verification"}, analysis
assert ref["pattern"] in {"commit-range-scan","branch-matrix-scan"}, ref
assert ref["requires_ref_matrix"] is True, ref
assert loop["pattern"] == "loop-until-done-skeleton", loop
assert loop["requires_loop_planner"] is True, loop
assert none["pattern"] == "none", none
assert all(item["execution_claim"] == "not_executed" for item in (analysis, ref, loop, none))
for item in (analysis, ref, loop, none):
    record=item["wizard_next_action_record"]
    assert record["executes_workflow"] is False, record
    assert record["spawns_agents"] is False, record
PY
wizard_output_root="$runtime_root/wizard-routes"
wizard_contract_root="$runtime_root/wizard-contracts"
python3 "$wizard_bridge" build-wizard-route-packet \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_analysis" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output-root "$wizard_output_root" \
  --format json >"$tmp_root/wizard-route-packet.json"
wizard_route_packet="$(python3 - "$tmp_root/wizard-route-packet.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["route_packet_path"])
PY
)"
wizard_route_packet_md="$(python3 - "$tmp_root/wizard-route-packet.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["route_packet_md_path"])
PY
)"
require_file_abs "$wizard_route_packet"
require_file_abs "$wizard_route_packet_md"
grep -Fq "artifact-root-only" "$wizard_route_packet_md" || fail "wizard route packet markdown missing artifact policy"
grep -Fq "不是 Verification Gate" "$wizard_route_packet_md" || fail "wizard route packet markdown missing Verification Gate policy"
grep -Fq "不替代 evidence" "$wizard_route_packet_md" || fail "wizard route packet markdown missing evidence policy"
grep -Fq "compile-from-slice" "$wizard_route_packet_md" || fail "wizard route packet markdown missing compile command"
if grep -Fq "## Required Finding Schema" "$wizard_route_packet_md"; then
  fail "wizard route packet markdown pasted prompt body"
fi
if grep -Fq "Sample readonly finding for workflow selftest." "$wizard_route_packet_md"; then
  fail "wizard route packet markdown pasted raw worker result"
fi
python3 - "$tmp_root/wizard-route-packet.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "wizard_workflow_route_packet_ready", data
assert data["route_modifier"] == "workflow-runtime", data
assert data["branch_inference_status"] == "explicit", data
assert data["foundation_status"] == "available", data
assert "wuyong-workflow-runtime" in data["optional_route_skills"], data
assert "wuyong-runtime-foundation" in data["optional_route_skills"], data
assert data["provided_inputs"]["refs"] == "", data
assert data["provided_inputs"]["work_units"] == "", data
record=data["wizard_next_action_record"]
assert record["kind"] in {"compile_workflow_contract","init_foundation","provide_refs","continue_without_workflow","blocked"}, record
assert record["executes_workflow"] is False, record
assert record["spawns_agents"] is False, record
assert record["writes_artifacts"] is True, record
assert data["execution_claim"] == "not_executed", data
PY
grep -Fq "wizard_next_action_kind" "$wizard_route_packet_md" || fail "wizard route packet markdown missing next action kind"
grep -Fq "wizard_next_action_label_zh" "$wizard_route_packet_md" || fail "wizard route packet markdown missing next action label"
python3 "$wizard_bridge" build-wizard-route-packet \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_analysis" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output-root "$context_root/wizard-routes" \
  --format json >"$tmp_root/wizard-route-packet-codex-context-blocked.json"
python3 - "$tmp_root/wizard-route-packet-codex-context-blocked.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "planning_required", data
assert data["error_code"] == "output_outside_runtime_root", data
assert data["execution_claim"] == "not_executed", data
record=data["wizard_next_action_record"]
assert record["kind"] == "blocked", record
assert record["executes_workflow"] is False, record
assert record["spawns_agents"] is False, record
PY
python3 "$wizard_bridge" build-wizard-route-packet \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_analysis" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output-root "$context_root/wizard-routes-override" \
  --allow-output-outside-runtime-root \
  --format json >"$tmp_root/wizard-route-packet-codex-context-override-blocked.json"
python3 - "$tmp_root/wizard-route-packet-codex-context-override-blocked.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "planning_required", data
assert data["error_code"] == "output_outside_runtime_root", data
assert "codex_context" in data["message"], data
PY
python3 "$wizard_bridge" build-wizard-route-packet \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_analysis" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output-root "$repo_dir/.git/wizard-routes" \
  --allow-output-outside-runtime-root \
  --format json >"$tmp_root/wizard-route-packet-git-override-blocked.json"
python3 - "$tmp_root/wizard-route-packet-git-override-blocked.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "planning_required", data
assert data["error_code"] == "output_outside_runtime_root", data
assert ".git" in data["message"], data
PY
python3 "$wizard_bridge" build-wizard-route-packet \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_analysis" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output-root "$skill_dir/blocked-route-output" \
  --allow-output-outside-runtime-root \
  --format json >"$tmp_root/wizard-route-packet-skill-source-override-blocked.json"
python3 - "$tmp_root/wizard-route-packet-skill-source-override-blocked.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "planning_required", data
assert data["error_code"] == "output_outside_runtime_root", data
assert "skill source" in data["message"], data
PY
outside_root="$tmp_root/outside-artifacts"
python3 "$wizard_bridge" build-wizard-route-packet \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_analysis" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output-root "$outside_root/wizard-routes" \
  --allow-output-outside-runtime-root \
  --format json >"$tmp_root/wizard-route-packet-outside-override.json"
python3 - "$tmp_root/wizard-route-packet-outside-override.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "wizard_workflow_route_packet_ready", data
assert data["execution_claim"] == "not_executed", data
assert data["wizard_next_action_record"]["executes_workflow"] is False, data
PY
python3 "$wizard_bridge" build-wizard-route-packet \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_analysis_ready" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output-root "$wizard_output_root" \
  --work-units "$work_units_plain" \
  --format json >"$tmp_root/wizard-route-packet-work-units.json"
python3 - "$tmp_root/wizard-route-packet-work-units.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "wizard_workflow_route_packet_ready", data
assert "sample-work-units" in data["provided_inputs"]["work_units"], data
assert any("compile-from-work-units" in command for command in data["recommended_commands"]), data
assert data["execution_claim"] == "not_executed", data
PY
python3 "$wizard_bridge" build-wizard-route-packet \
  --slice-contract "$loop_slice_contract" \
  --intent "$wizard_intent_loop" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output-root "$wizard_output_root" \
  --max-iterations 2 \
  --format json >"$tmp_root/wizard-route-packet-loop.json"
python3 - "$tmp_root/wizard-route-packet-loop.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "wizard_workflow_route_packet_ready", data
assert data["recommended_pattern"] == "loop-until-done-skeleton", data
assert data["provided_inputs"]["max_iterations"] == 2, data
assert any("--max-iterations 2" in command for command in data["recommended_commands"]), data
assert data["execution_claim"] == "not_executed", data
PY
python3 "$wizard_bridge" build-wizard-route-packet \
  --slice-contract "$loop_slice_contract" \
  --intent "$wizard_intent_loop" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output-root "$wizard_output_root" \
  --max-iterations 3 \
  --format json >"$tmp_root/wizard-route-packet-loop-3.json"
python3 - "$tmp_root/wizard-route-packet-loop.json" "$tmp_root/wizard-route-packet-loop-3.json" <<'PY'
import json,sys
first=json.load(open(sys.argv[1]))
second=json.load(open(sys.argv[2]))
assert first["route_id"] != second["route_id"], (first, second)
assert first["route_packet_path"] != second["route_packet_path"], (first, second)
assert first["provided_inputs"]["max_iterations"] == 2, first
assert second["provided_inputs"]["max_iterations"] == 3, second
PY
missing_impl="$tmp_root/missing-foundation-project"
mkdir -p "$missing_impl"
python3 "$wizard_bridge" build-wizard-route-packet \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_analysis" \
  --implementation-root "$missing_impl" \
  --runtime-root "$missing_impl/codex_artifact/aiskill-runtime" \
  --output-root "$missing_impl/codex_artifact/aiskill-runtime/wizard-routes" \
  --format json >"$tmp_root/wizard-route-packet-foundation-missing.json"
python3 - "$tmp_root/wizard-route-packet-foundation-missing.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["foundation_status"] == "missing", data
assert data["next_action"] == "init_project_runtime_foundation", data
assert data["execution_claim"] == "not_executed", data
PY
python3 "$wizard_bridge" build-wizard-route-packet \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_none" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output-root "$wizard_output_root" \
  --format json >"$tmp_root/wizard-route-packet-none.json"
python3 - "$tmp_root/wizard-route-packet-none.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "not_applicable_non_executable", data
assert data["workflow_control_status"] == "not-required", data
assert data["route_packet_created"] is False, data
assert data["artifact_paths"] == {}, data
PY
python3 "$wizard_bridge" build-wizard-route-packet \
  --slice-contract "$ref_slice_contract" \
  --intent "$wizard_intent_ref" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output-root "$wizard_output_root" \
  --format json >"$tmp_root/wizard-route-packet-ref-missing-refs.json"
python3 - "$tmp_root/wizard-route-packet-ref-missing-refs.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "wizard_workflow_route_packet_ready", data
assert data["route_recommendation"] == "use-workflow", data
assert data["recommended_pattern"] in {"commit-range-scan","branch-matrix-scan"}, data
assert data["workflow_contract_status"] == "compile_ready", data
assert data["missing_refs"] == ["refs"], data
assert data["next_action"] == "provide_refs", data
assert data["execution_claim"] == "not_executed", data
PY
python3 "$wizard_bridge" build-wizard-route-packet \
  --slice-contract "$ref_slice_contract" \
  --intent "$wizard_intent_ref" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output-root "$wizard_output_root" \
  --refs "$skill_dir/selftests/sample-refs.json" \
  --format json >"$tmp_root/wizard-route-packet-ref-with-refs.json"
wizard_route_packet_ref_md="$(python3 - "$tmp_root/wizard-route-packet-ref-with-refs.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["route_packet_md_path"])
PY
)"
require_file_abs "$wizard_route_packet_ref_md"
python3 - "$tmp_root/wizard-route-packet-ref-with-refs.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "wizard_workflow_route_packet_ready", data
assert data["missing_refs"] == [], data
assert data["next_action"] == "compile-from-wizard", data
assert data["workflow_contract_status"] == "compile_ready", data
assert data["provided_inputs"]["refs"].endswith(("sample-refs.json", "sample-refs.json.source")), data
assert any("compile-ref-matrix-analysis" in command for command in data["recommended_commands"]), data
assert data["execution_claim"] == "not_executed", data
PY
if grep -Fq '"repo_identity"' "$wizard_route_packet_ref_md"; then
  fail "wizard route packet markdown pasted refs file content"
fi
if grep -Fq "ref-feature-example" "$wizard_route_packet_ref_md"; then
  fail "wizard route packet markdown pasted refs entry content"
fi
python3 "$wizard_bridge" build-wizard-route-packet \
  --slice-contract "$ref_slice_contract" \
  --intent "$wizard_intent_ref" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output-root "$wizard_output_root" \
  --refs "$skill_dir/selftests/sample-refs-list.json" \
  --format json >"$tmp_root/wizard-route-packet-ref-with-refs-list.json"
python3 - "$tmp_root/wizard-route-packet-ref-with-refs.json" "$tmp_root/wizard-route-packet-ref-with-refs-list.json" <<'PY'
import json,sys
first=json.load(open(sys.argv[1]))
second=json.load(open(sys.argv[2]))
assert first["route_id"] != second["route_id"], (first, second)
assert first["route_packet_path"] != second["route_packet_path"], (first, second)
assert first["provided_inputs"]["refs"] != second["provided_inputs"]["refs"], (first, second)
PY
python3 "$wizard_bridge" compile-from-wizard \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_analysis" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output "$wizard_contract_root/wizard-compiled-analysis.json" \
  --format json >"$tmp_root/wizard-compile-analysis.json"
python3 "$orchestrator" validate-contract --contract "$wizard_contract_root/wizard-compiled-analysis.json" --format json >"$tmp_root/validate-wizard-compiled-analysis.json"
python3 - "$tmp_root/wizard-compile-analysis.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
record=data["wizard_next_action_record"]
assert data["status"] == "wizard_workflow_compiled", data
assert record["kind"] == "run_dry", record
assert record["executes_workflow"] is False, record
assert record["spawns_agents"] is False, record
PY
python3 "$wizard_bridge" compile-from-wizard \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_analysis" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output "$context_root/wizard-compiled-analysis.json" \
  --format json >"$tmp_root/wizard-compile-analysis-codex-context-blocked.json"
python3 - "$tmp_root/wizard-compile-analysis-codex-context-blocked.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "planning_required", data
assert data["error_code"] == "output_outside_runtime_root", data
assert data["wizard_next_action_record"]["kind"] == "blocked", data
assert data["execution_claim"] == "not_executed", data
PY
python3 "$wizard_bridge" compile-from-wizard \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_analysis" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output "$outside_root/wizard-compiled-analysis.json" \
  --allow-output-outside-runtime-root \
  --format json >"$tmp_root/wizard-compile-analysis-outside-override.json"
python3 - "$tmp_root/wizard-compile-analysis-outside-override.json" "$outside_root/wizard-compiled-analysis.json" <<'PY'
import json,sys
from pathlib import Path
data=json.load(open(sys.argv[1]))
assert data["status"] == "wizard_workflow_compiled", data
assert Path(data["workflow_contract_path"]).resolve() == Path(sys.argv[2]).resolve(), data
assert data["execution_claim"] == "not_executed", data
PY
python3 "$wizard_bridge" compile-from-wizard \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_analysis" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output "$context_root/wizard-compiled-analysis-override.json" \
  --allow-output-outside-runtime-root \
  --format json >"$tmp_root/wizard-compile-analysis-codex-context-override-blocked.json"
python3 - "$tmp_root/wizard-compile-analysis-codex-context-override-blocked.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "planning_required", data
assert data["error_code"] == "output_outside_runtime_root", data
assert "codex_context" in data["message"], data
PY
python3 "$wizard_bridge" compile-from-wizard \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_analysis" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output "$wizard_contract_root/wizard-compiled-analysis-dry.json" \
  --run-dry \
  --format json >"$tmp_root/wizard-compile-analysis-run-dry.json"
python3 - "$tmp_root/wizard-compile-analysis-run-dry.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "wizard_workflow_run_dry_ready", data
assert data["execution_claim"] == "not_executed", data
assert data["workflow_execution_mode"] == "managed-auto-readonly", data
assert data["workflow_auto_authorization_source"] == "explicit-workflow-skill", data
assert data["auto_agent_execution"] is True, data
assert data["host_delegation_packet_path"], data
assert data["result_intake_manifest_path"], data
record=data["wizard_next_action_record"]
assert record["kind"] == "host_delegate_workers", record
assert record["executes_workflow"] is False, record
assert record["spawns_agents"] is False, record
PY
python3 - "$tmp_root/auto-workflow-intent.json" <<'PY'
import json,sys
payload={
  "canonical_habit_resolution": {
    "canonical_habit_skill": "wuyong-habit",
    "habit_profile": "full"
  },
  "has_materialized_work_units": False,
  "has_refs": False,
  "preferred_pattern": "",
  "readonly": True,
  "risk_level": "low",
  "route_modifier": "workflow-runtime",
  "selected_menu_branch": 3,
  "task_kind": "code-analysis",
  "user_requested_auto_agents": True,
  "user_requested_auto_workflow": True,
  "user_requested_background_runtime": True,
  "user_requested_loop": False,
  "user_requested_ref_analysis": False,
  "user_requested_tournament": False,
  "user_requested_ultra": False,
  "user_requested_verification": True,
  "user_requested_workflow": True
}
json.dump(payload, open(sys.argv[1], "w"), ensure_ascii=False, sort_keys=True, indent=2)
PY
auto_workflow_contract="$wizard_contract_root/wizard-auto-workflow.json"
python3 "$wizard_bridge" prepare-auto-workflow \
  --slice-contract "$slice_contract" \
  --intent "$tmp_root/auto-workflow-intent.json" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output "$auto_workflow_contract" \
  --format json >"$tmp_root/prepare-auto-workflow.json"
auto_workflow_state="$(python3 - "$tmp_root/prepare-auto-workflow.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1])).get("workflow_state",""))
PY
)"
python3 - "$tmp_root/prepare-auto-workflow.json" "$auto_workflow_contract" "$auto_workflow_state" <<'PY'
import json
from pathlib import Path
import sys
data=json.load(open(sys.argv[1]))
contract=json.load(open(sys.argv[2]))
assert data["status"] == "auto_workflow_prepared", data
assert data["prepare_status"] == "wizard_workflow_run_dry_ready", data
assert data["workflow_execution_mode"] == "managed-auto-readonly", data
assert data["workflow_auto_authorization_source"] == "route_modifier-workflow-runtime", data
assert data["auto_background_runtime"] is True, data
assert data["auto_agent_execution"] is True, data
assert data.get("auto_commit_policy", "forbidden") == "forbidden", data
assert data.get("auto_push_policy", "forbidden") == "forbidden", data
assert data["verified_completion"] is False, data
assert Path(sys.argv[3]).exists(), data
assert contract["workflow_execution_mode"] == "managed-auto-readonly", contract
assert contract["auto_commit_policy"] == "forbidden", contract
assert contract["auto_push_policy"] == "forbidden", contract
PY
python3 "$wizard_bridge" start-auto-workflow \
  --workflow-state "$auto_workflow_state" \
  --driver auto-host-readonly \
  --format json >"$tmp_root/start-auto-workflow.json"
python3 - "$tmp_root/start-auto-workflow.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] in {"host_capability_required","auto_workflow_started","planning_required"}, data
assert data.get("workflow_execution_mode", "managed-auto-readonly") == "managed-auto-readonly", data
assert data.get("auto_commit_policy", "forbidden") == "forbidden", data
assert data.get("auto_push_policy", "forbidden") == "forbidden", data
assert data["execution_claim"] == "not_executed", data
assert data["verified_completion"] is False, data
assert data["next_action"] in {"configure-auto-agent-driver","auto-run","start-background-runtime","host_delegate_workers","planning_required"}, data
PY
python3 "$orchestrator" auto-run \
  --workflow-state "$auto_workflow_state" \
  --driver auto-host-readonly \
  --max-ticks 1 \
  --format json >"$tmp_root/auto-run-workers.json"
python3 - "$tmp_root/auto-run-workers.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] in {"auto_agent_driver_required","host_capability_required","auto_run_ready"}, data
assert data["auto_run_status"] in {"auto_agent_driver_required","host_capability_required","auto_run_ready"}, data
assert data["workflow_execution_mode"] == "managed-auto-readonly", data
assert data["ticks"] == 1, data
assert data["execution_claim"] == "not_executed", data
assert data["verified_completion"] is False, data
assert data["next_action"] in {"configure-auto-agent-driver","host_delegate_workers","host_delegate_verifiers","ingest_results","synthesize","closeout","complete","auto-run"}, data
PY
python3 "$workflowd" attach \
  --workflow-state "$auto_workflow_state" \
  --runtime-root "$runtime_root" \
  --format json >"$tmp_root/workflowd-attach.json"
python3 "$workflowd" status \
  --runtime-root "$runtime_root" \
  --format json >"$tmp_root/workflowd-status.json"
python3 "$workflowd" tick \
  --runtime-root "$runtime_root" \
  --driver auto-host-readonly \
  --format json >"$tmp_root/workflowd-tick.json"
python3 "$workflowd" stop \
  --runtime-root "$runtime_root" \
  --format json >"$tmp_root/workflowd-stop.json"
python3 - "$tmp_root/workflowd-attach.json" "$tmp_root/workflowd-status.json" "$tmp_root/workflowd-tick.json" "$tmp_root/workflowd-stop.json" <<'PY'
import json,sys
attach=json.load(open(sys.argv[1]))
status=json.load(open(sys.argv[2]))
tick=json.load(open(sys.argv[3]))
stop=json.load(open(sys.argv[4]))
assert attach["status"] == "attached", attach
assert status["status"] == "workflowd_status", status
assert status["raw_evidence_policy"] == "artifact-root-only", status
assert tick["status"] == "workflowd_tick_complete", tick
assert tick["active_workflows"], tick
assert tick["results"], tick
for item in tick["results"]:
    assert item["status"] in {"auto_agent_driver_required","host_capability_required","workflowd_run_once_complete"}, item
assert stop["status"] in {"workflowd_stopped","not-running"}, stop
PY
if find "$runtime_root/workflowd" -type f \( -iname '*supervisor*' -o -iname '*broker*' -o -iname '*tmux*' -o -iname '*browser*' -o -iname '*http*' \) -print | grep -q .; then
  find "$runtime_root/workflowd" -type f \( -iname '*supervisor*' -o -iname '*broker*' -o -iname '*tmux*' -o -iname '*browser*' -o -iname '*http*' \) -print >&2
  fail "workflowd created old control-plane artifacts"
fi
python3 "$orchestrator" start-background-runtime \
  --workflow-state "$auto_workflow_state" \
  --driver auto-host-readonly \
  --format json >"$tmp_root/start-background-runtime.json"
python3 - "$tmp_root/start-background-runtime.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] in {"background_runtime_unsupported","workflowd_started","already-running","planning_required"}, data
assert data.get("auto_commit_policy", "forbidden") == "forbidden", data
assert data.get("auto_push_policy", "forbidden") == "forbidden", data
PY
python3 "$orchestrator" background-runtime-status \
  --runtime-root "$runtime_root" \
  --format json >"$tmp_root/background-runtime-status.json"
python3 "$orchestrator" stop-background-runtime \
  --runtime-root "$runtime_root" \
  --format json >"$tmp_root/stop-background-runtime.json"
python3 - "$tmp_root/background-runtime-status.json" "$tmp_root/stop-background-runtime.json" <<'PY'
import json,sys
status=json.load(open(sys.argv[1]))
stop=json.load(open(sys.argv[2]))
assert status["status"] == "workflowd_status", status
assert stop["status"] in {"workflowd_stopped","not-running"}, stop
PY
python3 "$wizard_bridge" compile-from-wizard \
  --slice-contract "$slice_contract" \
  --intent "$wizard_intent_analysis" \
  --implementation-root "$missing_impl" \
  --runtime-root "$missing_impl/codex_artifact/aiskill-runtime" \
  --output "$missing_impl/codex_artifact/aiskill-runtime/wizard-contracts/wizard-compiled-analysis-dry-missing-foundation.json" \
  --run-dry \
  --format json >"$tmp_root/wizard-compile-analysis-run-dry-missing-foundation.json"
python3 - "$tmp_root/wizard-compile-analysis-run-dry-missing-foundation.json" "$missing_impl/codex_artifact/aiskill-runtime/wizard-contracts/wizard-compiled-analysis-dry-missing-foundation.json" <<'PY'
import json,sys
from pathlib import Path
data=json.load(open(sys.argv[1]))
assert data["status"] == "planning_required", data
assert data["error_code"] == "foundation_code_root_missing", data
assert data["foundation_status"] == "missing", data
assert data["next_action"] == "init_project_runtime_foundation", data
assert Path(data["workflow_contract_path"]).resolve() == Path(sys.argv[2]).resolve(), data
record=data["wizard_next_action_record"]
assert record["kind"] == "init_foundation", record
assert record["executes_workflow"] is False, record
assert record["spawns_agents"] is False, record
assert data["execution_claim"] == "not_executed", data
assert json.load(open(sys.argv[2]))["workflow_id"], data
PY
python3 "$wizard_bridge" compile-from-wizard \
  --slice-contract "$ref_slice_contract" \
  --intent "$wizard_intent_ref" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --refs "$skill_dir/selftests/sample-refs.json" \
  --output "$wizard_contract_root/wizard-compiled-ref.json" \
  --format json >"$tmp_root/wizard-compile-ref.json"
python3 "$orchestrator" validate-contract --contract "$wizard_contract_root/wizard-compiled-ref.json" --format json >"$tmp_root/validate-wizard-compiled-ref.json"
python3 - "$wizard_contract_root/wizard-compiled-ref.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["ref_matrix_analysis"]["enabled"] is True, data
assert data["pattern"] in {"commit-range-scan","branch-matrix-scan"}, data
PY
python3 "$wizard_bridge" compile-from-wizard \
  --slice-contract "$loop_slice_contract" \
  --intent "$wizard_intent_loop" \
  --implementation-root "$impl" \
  --runtime-root "$runtime_root" \
  --output "$wizard_contract_root/wizard-compiled-loop.json" \
  --max-iterations 2 \
  --format json >"$tmp_root/wizard-compile-loop.json"
python3 "$orchestrator" validate-contract --contract "$wizard_contract_root/wizard-compiled-loop.json" --format json >"$tmp_root/validate-wizard-compiled-loop.json"
python3 - "$wizard_contract_root/wizard-compiled-loop.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["pattern"] == "loop-until-done-skeleton", data
assert data["loop_policy"]["max_iterations"] == 2, data
assert data["loop_policy"]["automatic_execution"] is False, data
PY
python3 "$wizard_bridge" resume-from-wizard --workflow-state "$workflow_state" --format json >"$tmp_root/wizard-resume.json"
python3 - "$tmp_root/wizard-resume.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "wizard_workflow_resume_ready", data
assert data["resume_packet_path"], data
assert data["recommended_command"], data
assert data["execution_claim"] == "not_executed", data
record=data["wizard_next_action_record"]
assert record["kind"] in {"resume_workflow","inspect_audit","host_delegate_workers","host_delegate_verifiers","verification_gate"}, record
assert record["executes_workflow"] is False, record
assert record["spawns_agents"] is False, record
PY
if grep -Fq "## Required Finding Schema" "$workflow_root/checkpoint_summary.md"; then
  fail "checkpoint summary pasted worker prompt body"
fi
cp "$workflow_state" "$tmp_root/repair-state.json"
python3 - "$tmp_root/repair-state.json" <<'PY'
import json,sys
path=sys.argv[1]
data=json.load(open(path))
data.pop("finding_index_path", None)
json.dump(data, open(path,"w"), ensure_ascii=False, sort_keys=True, indent=2)
PY
python3 "$orchestrator" repair-workflow-state --workflow-state "$tmp_root/repair-state.json" --mode dry-run --format json >"$tmp_root/repair-missing-finding-dry-run.json"
python3 "$orchestrator" repair-workflow-state --workflow-state "$tmp_root/repair-state.json" --mode apply --format json >"$tmp_root/repair-missing-finding-apply.json"
python3 - "$tmp_root/repair-missing-finding-dry-run.json" "$tmp_root/repair-missing-finding-apply.json" "$tmp_root/repair-state.json" <<'PY'
import json,sys
dry=json.load(open(sys.argv[1]))
applied=json.load(open(sys.argv[2]))
state=json.load(open(sys.argv[3]))
assert dry["status"] == "workflow_repair_planned", dry
assert any(item["field"] == "finding_index_path" for item in dry["repairs"]), dry
assert dry["state_written"] is False, dry
assert applied["status"] == "workflow_repaired", applied
assert applied["state_written"] is True, applied
assert state["finding_index_path"].endswith("finding_index.json"), state
assert "runtime_agent_id" not in state, state
PY
python3 - "$workflow_root/fake-verified-completion.json" <<'PY'
import json,sys
json.dump({"verified_completion": True, "note": "synthetic blocker fixture"}, open(sys.argv[1],"w"), ensure_ascii=False)
PY
python3 "$orchestrator" audit-workflow --workflow-state "$workflow_state" --format json >"$tmp_root/workflow-audit-blocker.json"
python3 - "$workflow_root/workflow_audit.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["audit_status"] == "blocked", data
assert any("verified_completion" in item for item in data["blockers"]), data
PY
rm -f "$workflow_root/fake-verified-completion.json"
python3 "$orchestrator" audit-workflow --workflow-state "$workflow_state" --format json >"$tmp_root/workflow-audit-cleaned.json"
python3 - "$workflow_root/finding_gate.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["finding_gate_status"] == "blocked", data
assert data["ready_for_verification"] is False, data
PY
python3 "$orchestrator" closeout --workflow-state "$workflow_state" --verification-result "$skill_dir/selftests/sample-verification-pass-with-evidence.json" --format json >"$tmp_root/closeout-conflict-pass.json"
python3 "$orchestrator" run-dry --contract "$contract" --implementation-root "$impl" --runtime-root "$runtime_root" --format json >"$tmp_root/run-dry.json"
python3 "$orchestrator" run-dry --contract "$tmp_root/compiled-work-units.json" --implementation-root "$impl" --runtime-root "$runtime_root" --format json >"$tmp_root/run-dry-compiled-work-units.json"

require_file_abs "$workflow_root/worker_prompts/wu-read-docs.md"
require_file_abs "$workflow_root/worker_results/wu-read-docs.json"
require_file_abs "$workflow_root/verifier_results/verifier-finding-docs-1.json"
require_file_abs "$workflow_root/verifier_results/verifier-finding-tests-duplicate.json"
require_file_abs "$workflow_root/verifier_results/verifier-finding-security-1.json"
require_file_abs "$workflow_root/synthesis.md"
require_file_abs "$workflow_root/synthesis.json"
require_file_abs "$workflow_root/closeout.json"
require_file_abs "$workflow_root/closeout.md"
require_file_abs "$workflow_root/pattern-plan.json"
require_file_abs "$workflow_root/primitive-contracts/fan_out.json"

python3 - "$workflow_root/closeout.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["completion_decision"] != "done", data
assert data["status"] in {"closed_partial", "closed_blocked"}, data
assert data["conflict_summary"]["conflict_count"] >= 1, data
assert data["finding_gate_status"] == "blocked", data
assert data["finding_gate_ready"] is False, data
PY

python3 - "$contract_plain" "$tmp_root/clean-unverified-contract.txt" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
data["workflow_id"]="wf-selftest-clean-unverified"
data["source_run_id"]="run-workflow-selftest-clean-unverified"
data["work_units"]=[unit for unit in data["work_units"] if unit["work_unit_id"] == "wu-read-docs"]
json.dump(data, open(sys.argv[2],"w"), ensure_ascii=False, sort_keys=True, indent=2)
PY
python3 "$orchestrator" plan --contract "$tmp_root/clean-unverified-contract.txt" --implementation-root "$impl" --runtime-root "$runtime_root" --format json >"$tmp_root/plan-clean-unverified.json"
workflow_state_unverified="$(python3 - "$tmp_root/plan-clean-unverified.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["workflow_state"])
PY
)"
workflow_root_unverified="$(python3 - "$tmp_root/plan-clean-unverified.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["workflow_root"])
PY
)"
python3 "$orchestrator" emit-worker-prompts --workflow-state "$workflow_state_unverified" --format json >"$tmp_root/emit-clean-unverified.json"
ingest_worker_fixture_with_assignment "$workflow_state_unverified" "$skill_dir/selftests/sample-worker-result.json" "$tmp_root/ingest-clean-unverified.json"
python3 "$orchestrator" build-finding-index --workflow-state "$workflow_state_unverified" --format json >"$tmp_root/finding-clean-unverified.json"
python3 "$orchestrator" build-verifier-wave --workflow-state "$workflow_state_unverified" --format json >"$tmp_root/verifier-clean-unverified.json"
python3 "$orchestrator" synthesize --workflow-state "$workflow_state_unverified" --format json >"$tmp_root/synthesize-clean-unverified.json"
python3 "$orchestrator" closeout --workflow-state "$workflow_state_unverified" --verification-result "$skill_dir/selftests/sample-verification-pass-with-evidence.json" --format json >"$tmp_root/closeout-clean-pass-gate-not-ready.json"
python3 - "$workflow_root_unverified/closeout.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] != "closed_done", data
assert data["finding_gate_ready"] is False, data
assert data["verification_evidence_status"] == "present", data
PY
python3 "$orchestrator" closeout --workflow-state "$workflow_state_unverified" --verification-result "$skill_dir/selftests/sample-verification-unverified.json" --format json >"$tmp_root/closeout-clean-unverified.json"
python3 - "$workflow_root_unverified/closeout.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "closed_unverified", data
PY

python3 - "$contract_plain" "$tmp_root/clean-done-contract.txt" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
data["workflow_id"]="wf-selftest-clean-done"
data["source_run_id"]="run-workflow-selftest-clean-done"
data["work_units"]=[unit for unit in data["work_units"] if unit["work_unit_id"] == "wu-read-docs"]
json.dump(data, open(sys.argv[2],"w"), ensure_ascii=False, sort_keys=True, indent=2)
PY
python3 "$orchestrator" plan --contract "$tmp_root/clean-done-contract.txt" --implementation-root "$impl" --runtime-root "$runtime_root" --format json >"$tmp_root/plan-clean-done.json"
workflow_state_done="$(python3 - "$tmp_root/plan-clean-done.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["workflow_state"])
PY
)"
workflow_root_done="$(python3 - "$tmp_root/plan-clean-done.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["workflow_root"])
PY
)"
python3 "$orchestrator" emit-worker-prompts --workflow-state "$workflow_state_done" --format json >"$tmp_root/emit-clean-done.json"
ingest_worker_fixture_with_assignment "$workflow_state_done" "$skill_dir/selftests/sample-worker-result.json" "$tmp_root/ingest-clean-done.json"
python3 "$orchestrator" build-finding-index --workflow-state "$workflow_state_done" --format json >"$tmp_root/finding-clean-done.json"
python3 "$orchestrator" build-verifier-wave --workflow-state "$workflow_state_done" --format json >"$tmp_root/verifier-clean-done.json"
python3 "$orchestrator" ingest-verifier-result --workflow-state "$workflow_state_done" --result "$skill_dir/selftests/sample-verifier-result.json" --format json >"$tmp_root/ingest-clean-done-verifier.json"
python3 "$orchestrator" synthesize --workflow-state "$workflow_state_done" --format json >"$tmp_root/synthesize-clean-done.json"
python3 "$orchestrator" closeout --workflow-state "$workflow_state_done" --verification-result "$skill_dir/selftests/sample-verification-pass-with-evidence.json" --format json >"$tmp_root/closeout-clean-done.json"
python3 - "$workflow_root_done/closeout.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "closed_done", data
assert data["verification_evidence_status"] == "present", data
assert data["finding_gate_status"] == "ready_for_verification", data
assert data["finding_gate_ready"] is True, data
PY

python3 - "$workflow_root/primitive-contracts/fan_out.json" "$tmp_root/run-dry-compiled-work-units.json" <<'PY'
import json,sys
primitive=json.load(open(sys.argv[1]))
dry=json.load(open(sys.argv[2]))
assert primitive["pattern"] == "fan-out-and-synthesize", primitive
assert primitive["skeleton_only"] is False, primitive
assert dry["execution_claim"] == "not_executed", dry
assert dry["pattern"] == "fan-out-and-synthesize", dry
assert dry["host_delegation_packet_path"], dry
assert dry["host_delegation_packet_md_path"], dry
assert dry["result_intake_manifest_path"], dry
assert dry["result_intake_manifest_md_path"], dry
PY

if [[ -d "$context_root/wuyong-workflow-runtime" ]]; then
  fail "workflow-specific runtime code root was created under codex_context"
fi
if find "$context_root" -path "$context_root/wuyong-runtime-foundation/selftests" -prune -o -type f \( -name '*worker-result*' -o -name '*host-worker-result*' -o -name '*raw*' -o -name '*transcript*' -o -name '*result-dump*' \) -print | grep -q .; then
  fail "raw worker result or raw evidence-like file found under codex_context"
fi
if find "$runtime_root" -type f -name '*.json' -print0 | xargs -0 grep -F '"verified_completion": true' >/dev/null 2>&1; then
  fail "cache or workflow result marked verified_completion=true"
fi
if grep -R "external-agent-driver" "$workflow_root" | grep -v "external-agent-driver_enabled" >/dev/null 2>&1; then
  :
fi

python3 - "$skill_dir/SKILL.md" <<'PY'
from pathlib import Path
import sys

text = Path(sys.argv[1]).read_text(encoding="utf-8")
if not text.startswith("---\n"):
    raise SystemExit("SKILL.md missing frontmatter")
end = text.find("\n---\n", 4)
if end == -1:
    raise SystemExit("SKILL.md frontmatter is not closed")
keys = [line.split(":", 1)[0].strip() for line in text[4:end].splitlines() if line.strip()]
if keys != ["name", "description"]:
    raise SystemExit(f"frontmatter keys must be name, description only: {keys}")
PY

cd "$repo_dir"
python3 scripts/sync_skill_capabilities.py --skill wuyong-workflow-runtime --check >/dev/null
python3 wuyong-workflow-runtime/scripts/release_readiness.py >/dev/null

echo "PASS: wuyong-workflow-runtime self-test"
