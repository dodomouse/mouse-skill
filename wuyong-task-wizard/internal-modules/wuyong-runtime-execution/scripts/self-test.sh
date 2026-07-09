#!/usr/bin/env bash
set -euo pipefail

module_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp_dir="$(mktemp -d "${TMPDIR:-/tmp}/wuyong-runtime-execution-selftest.XXXXXX")"
trap 'rm -rf "$tmp_dir"' EXIT

work_unit="$tmp_dir/work-unit.json"
result="$tmp_dir/result.json"
state_file="$tmp_dir/state.txt"
artifact_root="$tmp_dir/artifacts"

python3 - "$work_unit" "$state_file" "$artifact_root" <<'PY'
import json
import sys
from pathlib import Path

work_unit, state_file, artifact_root = sys.argv[1:4]
payload = {
    "id": "selftest-execute-command",
    "action": "execute_command",
    "target": "backend process",
    "allowed_paths": [str(Path(state_file).parent)],
    "params": {
        "command": [
            sys.executable,
            "-c",
            "from pathlib import Path; import sys; print('fake-token-secret'); Path(sys.argv[1]).write_text('runtime-state-changed', encoding='utf-8')",
            state_file,
        ],
        "cwd": str(Path(state_file).parent),
        "artifact_root": artifact_root,
        "allowed_paths": [str(Path(state_file).parent)],
        "state_files": [state_file],
        "timeout_seconds": 10,
    },
}
Path(work_unit).write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
PY

python3 "$module_dir/scripts/executor.py" validate-work-unit --work-unit "$work_unit" --format json >/dev/null
python3 "$module_dir/scripts/executor.py" execute-work-unit --work-unit "$work_unit" --output "$result" --format json >/dev/null

python3 - "$result" "$state_file" <<'PY'
import json
import sys
from pathlib import Path

result_path, state_file = sys.argv[1:3]
result = json.loads(Path(result_path).read_text(encoding="utf-8"))
assert result["success"] is True, result
assert result["execution_claim"] == "executed", result
assert "state file(s) changed" in result["state_change"], result
assert result["observation"]["process_state"]["returncode"] == 0, result
assert result["evidence"]["artifacts"], result
assert result["evidence"]["state_delta"], result
logs = result["observation"]["logs"]
assert "stdout_preview" not in logs and "stderr_preview" not in logs, result
assert "fake-token-secret" not in json.dumps(result), result
assert logs["stdout_bytes"] > 0 and logs["stdout_sha256"].startswith("sha256:"), result
assert Path(state_file).read_text(encoding="utf-8") == "runtime-state-changed"
for artifact in result["evidence"]["artifacts"]:
    assert Path(artifact).exists(), artifact
PY

unsupported="$tmp_dir/unsupported.json"
python3 - "$unsupported" "$artifact_root" <<'PY'
import json
import sys
from pathlib import Path

Path(sys.argv[1]).write_text(json.dumps({"id": "unsupported", "action": "simulate", "target": "none", "params": {"artifact_root": sys.argv[2]}}), encoding="utf-8")
PY
if python3 "$module_dir/scripts/executor.py" validate-work-unit --work-unit "$unsupported" --format json >/dev/null; then
  echo "unsupported action unexpectedly validated" >&2
  exit 1
fi

python3 "$module_dir/selftests/runtime_execution_boundary_cases.py"

echo "PASS wuyong-runtime-execution self-test"
