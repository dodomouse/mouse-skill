#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"
repo_dir="$(cd "$skill_dir/.." && pwd)"
tmp_root="$(mktemp -d)"
trap 'rm -rf "$tmp_root"' EXIT

impl="$tmp_root/project"
mkdir -p "$impl"
context_root="$impl/codex_context"
artifact_root="$impl/codex_artifact"

require_file() {
  if [[ ! -f "$1" ]]; then
    echo "Missing file: $1" >&2
    exit 1
  fi
}

require_contains() {
  if ! grep -Fq "$2" "$1"; then
    echo "Missing marker '$2' in $1" >&2
    exit 1
  fi
}

python3 "$skill_dir/scripts/init_project_runtime.py" \
  --implementation-root "$impl" \
  --context-root "$context_root" \
  --artifact-root "$artifact_root" \
  --format json >"$tmp_root/init.json"

code_root="$context_root/wuyong-runtime-foundation"
runtime_root="$artifact_root/aiskill-runtime"
ctl="$code_root/foundationctl.py"

require_file "$ctl"
require_file "$code_root/runtime.policy.json"
require_file "$code_root/runtime_core.py"
require_file "$code_root/spawn_driver.py"
require_file "$code_root/worktree_adapter.py"
require_file "$code_root/agent_result_cache.py"
require_file "$code_root/runner_primitives.py"
require_file "$runtime_root/runtime.sqlite"

require_contains "$code_root/runtime.policy.json" "worker agents commit"
require_contains "$code_root/runtime.policy.json" "old Supervisor runtime scheduler"
require_contains "$code_root/runtime.policy.json" "raw evidence in codex_context"

if find "$code_root" -type f \( -name '*raw*' -o -name '*transcript*' -o -name '*test-output*' \) | grep -q .; then
  echo "Raw evidence-like files found under codex_context runtime code root" >&2
  exit 1
fi

export WUYONG_RUNTIME_FOUNDATION_ARTIFACT_ROOT="$runtime_root"
python3 "$ctl" --runtime-root "$runtime_root" status --implementation-root "$impl" --format json >"$tmp_root/status.json"
python3 "$ctl" --runtime-root "$runtime_root" runtime init-run --slice-contract "$code_root/selftests/sample-slice-contract.json" --format json >"$tmp_root/run.json"
run_id="$(python3 - "$tmp_root/run.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["run_id"])
PY
)"
python3 "$ctl" runtime show --run-id "$run_id" --runtime-root "$runtime_root" --format json >"$tmp_root/show.json"
python3 "$ctl" --runtime-root "$runtime_root" primitive list --format json >"$tmp_root/primitives.json"
python3 "$ctl" --runtime-root "$runtime_root" primitive validate --contract "$code_root/selftests/sample-primitive-contract.json" --format json >"$tmp_root/primitive-validate.json"
python3 "$ctl" --runtime-root "$runtime_root" primitive plan --contract "$code_root/selftests/sample-primitive-contract.json" --format json >"$tmp_root/primitive-plan.json"
python3 "$ctl" --runtime-root "$runtime_root" spawn plan --run-id "$run_id" --work-units "$code_root/selftests/sample-work-units.json" --driver dry-run --format json >"$tmp_root/spawn-plan.json"
python3 "$ctl" --runtime-root "$runtime_root" spawn plan --run-id "$run_id" --work-units "$code_root/selftests/sample-work-units-list.json" --driver dry-run --format json >"$tmp_root/spawn-plan-list.json"
python3 "$ctl" --runtime-root "$runtime_root" spawn emit-prompts --run-id "$run_id" --output-dir "$runtime_root/runs/$run_id/prompts" --format json >"$tmp_root/prompts.json"
python3 "$ctl" --runtime-root "$runtime_root" spawn plan --run-id "$run_id" --work-units "$code_root/selftests/sample-work-units.json" --driver external-agent-driver-gated --format json >"$tmp_root/external.json"
python3 - "$tmp_root/external.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "blocked_by_default", data
PY
python3 "$ctl" --runtime-root "$runtime_root" spawn ingest-result --run-id "$run_id" --result "$code_root/selftests/sample-worker-result.json" --format json >"$tmp_root/ingest.json"
python3 "$ctl" --runtime-root "$runtime_root" cache store --result "$code_root/selftests/sample-worker-result.json" --format json >"$tmp_root/cache-store.json"
python3 "$ctl" cache lookup --cache-key selftest-cache-key --runtime-root "$runtime_root" --format json >"$tmp_root/cache-lookup.json"
python3 "$ctl" --runtime-root "$runtime_root" cache invalidate --scope selftest --reason selftest --format json >"$tmp_root/cache-invalidate.json"
python3 "$ctl" --runtime-root "$runtime_root" worktree plan --repo "$repo_dir" --refs "$code_root/selftests/sample-refs.json" --mode read-only --format json >"$tmp_root/worktree-plan.json"
python3 "$ctl" --runtime-root "$runtime_root" worktree plan --repo "$repo_dir" --refs "$code_root/selftests/sample-refs-list.json" --mode read-only --format json >"$tmp_root/worktree-plan-list.json"

if python3 "$ctl" --runtime-root "$runtime_root" worktree create-readonly --repo "$repo_dir" --ref HEAD --format json >"$tmp_root/worktree-blocked.json"; then
  echo "worktree create-readonly without policy gate unexpectedly passed" >&2
  exit 1
fi
python3 - "$tmp_root/worktree-blocked.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
assert data["status"] == "blocked", data
assert data["error_code"] == "policy_decision_required", data
PY

if command -v git >/dev/null 2>&1; then
  git_repo="$tmp_root/git-repo"
  mkdir -p "$git_repo"
  git -C "$git_repo" init -q
  git -C "$git_repo" config user.email selftest@example.invalid
  git -C "$git_repo" config user.name "Self Test"
  printf 'selftest\n' >"$git_repo/README.md"
  git -C "$git_repo" add README.md
  git -C "$git_repo" commit -q -m "selftest"
  python3 "$ctl" --runtime-root "$runtime_root" worktree create-readonly --repo "$git_repo" --ref HEAD --confirmed-readonly-scan --format json >"$tmp_root/worktree-create.json"
  worktree_id="$(python3 - "$tmp_root/worktree-create.json" <<'PY'
import json,sys
print(json.load(open(sys.argv[1]))["worktree_id"])
PY
)"
  python3 "$ctl" --runtime-root "$runtime_root" worktree cleanup-plan --worktree-id "$worktree_id" --format json >"$tmp_root/worktree-cleanup-plan.json"
  python3 "$ctl" --runtime-root "$runtime_root" worktree cleanup --worktree-id "$worktree_id" --policy-decision allow --format json >"$tmp_root/worktree-cleanup.json"
fi

if [[ -d "$runtime_root/runs/$run_id/prompts" ]] && [[ ! -d "$code_root/runs" ]]; then
  :
else
  echo "Prompt artifacts were not routed to artifact root" >&2
  exit 1
fi

echo "PASS: wuyong-runtime-foundation self-test"
