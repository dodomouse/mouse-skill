#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"
repo_dir="$skill_dir"
while [[ "$repo_dir" != "/" && ! -f "$repo_dir/wuyong-skill-versions.md" ]]; do
  repo_dir="$(dirname "$repo_dir")"
done
[[ -f "$repo_dir/wuyong-skill-versions.md" ]] || {
  echo "FAIL: repository root not found" >&2
  exit 1
}
cli="$skill_dir/scripts/chrome_access.py"
tmp_root="$(mktemp -d)"
artifact_root="$tmp_root/artifacts"

cleanup() {
  rm -rf "$tmp_root"
}
trap cleanup EXIT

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
  grep -Fq "$needle" "$skill_dir/$file" || fail "$file missing marker: $needle"
}

require_json_status() {
  local file="$1"
  shift
  python3 - "$file" "$@" <<'PY'
import json
import sys
from pathlib import Path

data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
allowed = set(sys.argv[2:])
status = data.get("status")
if status not in allowed:
    raise SystemExit(f"unexpected status {status!r}, expected one of {sorted(allowed)}")
if data.get("credential_values_exported") is not False:
    raise SystemExit("credential_values_exported must be false")
PY
}

require_file "MODULE.md"
require_file "VERSION"
require_file "module.capability.json"
require_file "README.md"
require_file "scripts/chrome_access.py"
require_file "references/foreground-control-contract.md"
require_file "references/platform-adapters.md"
require_file "references/privacy-and-auth-boundary.md"
require_file "references/credential-sensitive-read-policy.md"
require_file "references/allowed-actions.md"
require_file "references/download-policy.md"
require_file "references/readonly-worker-integration.md"
require_file "references/wizard-integration.md"
require_file "templates/chrome-access-request.schema.json"
require_file "templates/chrome-action-plan.schema.json"
require_file "templates/chrome-access-result.schema.json"
require_file "templates/chrome-credential-inspection.schema.json"
require_file "templates/chrome-download-manifest.schema.json"
require_file "templates/chrome-readonly-worker-request.schema.json"
require_file "templates/page-observation.md"
require_file "templates/chrome-access-policy.json"
require_file "selftests/sample-readonly-request.json"
require_file "selftests/sample-assisted-action-plan.json"
require_file "selftests/sample-blocked-sensitive-action.json"
require_file "selftests/sample-credential-inspection-request.json"
require_file "selftests/sample-download-request.json"
require_file "selftests/sample-readonly-worker-request.json"
require_file "selftests/sample-readonly-worker-raw-token-blocked.json"
require_file "selftests/sample-readonly-worker-forbidden-inputs-ok.json"
require_file "selftests/sample-page-observation.json"

version="$(tr -d '\r\n' < "$skill_dir/VERSION")"
[[ "$version" == "0.2" ]] || fail "VERSION must be 0.2"

capability_json="$tmp_root/module.capability.json"
PYTHONPATH="$repo_dir/scripts${PYTHONPATH:+:$PYTHONPATH}" python3 - "$skill_dir/module.capability.json" "$capability_json" <<'PY'
import json
import sys
from pathlib import Path

from skill_capability_lib import read_text

source = Path(sys.argv[1])
target = Path(sys.argv[2])
data = json.loads(read_text(source))
target.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
PY
python3 -m json.tool "$capability_json" >/dev/null
python3 -m py_compile "$cli"

require_contains "MODULE.md" "foreground-readonly"
require_contains "MODULE.md" "raw_credential_export_blocked"
require_contains "MODULE.md" "download_policy_required"
require_contains "MODULE.md" "不是 public menu item"
require_contains "references/credential-sensitive-read-policy.md" "raw cookie export"
require_contains "references/download-policy.md" "high_risk_download_blocked"
require_contains "references/readonly-worker-integration.md" "host-mediated"

for command in \
  status \
  adapter-capabilities \
  validate-request \
  open-url-foreground \
  observe-foreground-page \
  capture-visible-text \
  inspect-credentials-redacted \
  download-file \
  finalize-download \
  run-action-plan \
  start-readonly-worker \
  export-observation-summary; do
  python3 "$cli" "$command" --help >/dev/null
done

python3 "$cli" status --format json > "$tmp_root/status.json"
require_json_status "$tmp_root/status.json" chrome_foreground_access_available chrome_foreground_access_unavailable manual_fallback_required

python3 "$cli" adapter-capabilities --format json > "$tmp_root/adapter-capabilities.json"
require_json_status "$tmp_root/adapter-capabilities.json" adapter_capabilities_reported

readonly_request="$skill_dir/selftests/sample-readonly-request.json"
python3 "$cli" validate-request --request "$readonly_request" --format json > "$tmp_root/valid.json"
require_json_status "$tmp_root/valid.json" chrome_access_request_valid

interaction_request="$tmp_root/foreground-interaction-request.json"
interaction_plan="$tmp_root/foreground-interaction-action-plan.json"
forbidden_send_plan="$tmp_root/forbidden-send-action-plan.json"
python3 - "$readonly_request" "$interaction_request" "$interaction_plan" "$forbidden_send_plan" <<'PY'
import json
import sys
from pathlib import Path

request = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
request.update(
    {
        "allow_click": False,
        "allow_type": False,
        "allowed_actions": ["activate-chrome", "navigate", "wait", "click", "type", "hotkey"],
        "max_actions": 6,
        "mode": "foreground-controlled-gated",
        "purpose": "授权域名内的前台普通点击和输入",
    }
)
plan = {
    "actions": [
        {"action": "click", "requires_confirmation": True, "target_description": "editor", "value": ""},
        {
            "action": "type",
            "requires_confirmation": True,
            "target_description": "editor",
            "value": "Polish this sentence without submitting it.",
        },
        {"action": "hotkey", "requires_confirmation": True, "target_description": "move focus", "value": "tab"},
    ],
    "max_actions": 6,
    "proposal_only": False,
}
forbidden = {
    "actions": [
        {"action": "click", "requires_confirmation": True, "target_description": "send message button", "value": ""}
    ],
    "max_actions": 1,
    "proposal_only": False,
}
Path(sys.argv[2]).write_text(json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8")
Path(sys.argv[3]).write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
Path(sys.argv[4]).write_text(json.dumps(forbidden, ensure_ascii=False, indent=2), encoding="utf-8")
PY
python3 "$cli" validate-request --request "$interaction_request" --format json > "$tmp_root/interaction-valid.json"
require_json_status "$tmp_root/interaction-valid.json" chrome_access_request_valid

python3 "$cli" run-action-plan \
  --request "$interaction_request" \
  --action-plan "$interaction_plan" \
  --artifact-root "$artifact_root" \
  --format json > "$tmp_root/interaction-proposal.out.json"
require_json_status "$tmp_root/interaction-proposal.out.json" action_plan_proposal_ready

WUYONG_CHROME_ACCESS_FORCE_MANUAL_FALLBACK=1 python3 "$cli" run-action-plan \
  --request "$interaction_request" \
  --action-plan "$interaction_plan" \
  --artifact-root "$artifact_root" \
  --user-confirmation-token explicit-test-token \
  --format json > "$tmp_root/interaction-manual-fallback.out.json"
require_json_status "$tmp_root/interaction-manual-fallback.out.json" manual_fallback_required

python3 "$cli" run-action-plan \
  --request "$interaction_request" \
  --action-plan "$forbidden_send_plan" \
  --artifact-root "$artifact_root" \
  --format json > "$tmp_root/interaction-forbidden-send.out.json"
require_json_status "$tmp_root/interaction-forbidden-send.out.json" destructive_action_blocked

python3 - "$cli" "$interaction_request" "$interaction_plan" "$tmp_root/mock-action-artifacts" <<'PY'
import importlib.util
import json
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("chrome_access", Path(sys.argv[1]))
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(module)

request = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
plan = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
root = Path(sys.argv[4])

module.current_adapter = lambda: {
    "status": "chrome_foreground_access_available",
    "adapter": "macos-applescript",
    "platform": "macos",
}
module.chrome_running_macos = lambda: True
module.active_tab_metadata_macos = lambda: {
    "status": "page_observed",
    "observed_url": "https://example.invalid/readonly",
    "title": "Example",
}
module.execute_click_macos = lambda item: {"status": "action_executed"}
module.execute_type_macos = lambda item, req: {"status": "action_executed", "clipboard_restored": True}
module.execute_hotkey_macos = lambda item: {"status": "action_executed"}

result = module.run_action_plan(request, plan, root, "explicit-test-token")
if result.get("status") != "action_plan_completed":
    raise SystemExit(f"expected action_plan_completed, got {result}")
executed = result.get("executed_actions") or []
if [item.get("action") for item in executed] != ["click", "type", "hotkey"]:
    raise SystemExit(f"unexpected executed action list: {executed}")
action_log = json.loads((Path(result["artifact_dir"]) / "action-log.json").read_text(encoding="utf-8"))
if "Polish this sentence without submitting it." in json.dumps(action_log, ensure_ascii=False):
    raise SystemExit("action log must not contain raw typed value")
PY

python3 - "$cli" "$interaction_request" "$tmp_root/windows-action-plan.json" "$tmp_root/mock-windows-action-artifacts" <<'PY'
import importlib.util
import json
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("chrome_access", Path(sys.argv[1]))
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(module)

request = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
request["allowed_actions"] = ["activate-chrome", "navigate", "wait"]
request["max_actions"] = 3
plan = {
    "actions": [
        {"action": "activate-chrome", "requires_confirmation": True, "target_description": "ordinary foreground Chrome"},
        {
            "action": "navigate",
            "requires_confirmation": True,
            "target_description": "requested_url",
            "value": "https://example.invalid/readonly",
        },
        {"action": "wait", "requires_confirmation": True, "target_description": "page settle", "value": "0"},
    ],
    "max_actions": 3,
    "proposal_only": False,
}
Path(sys.argv[3]).write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
root = Path(sys.argv[4])

module.current_adapter = lambda: {
    "status": "chrome_foreground_access_available",
    "adapter": "windows-ui-automation",
    "platform": "windows",
}
module.chrome_running_windows = lambda: True
calls = []

def fake_activate_windows():
    calls.append(("activate",))
    return {"status": "action_executed"}

def fake_open_url_windows(url):
    calls.append(("open", url))
    return {"status": "chrome_url_opened_foreground", "adapter": "windows-ui-automation"}

module.activate_chrome_windows = fake_activate_windows
module.open_url_windows = fake_open_url_windows

caps = module.adapter_capabilities()
if caps.get("capabilities", {}).get("open_url_foreground") != "implemented":
    raise SystemExit(f"expected Windows open_url_foreground implemented, got {caps}")
if caps.get("capabilities", {}).get("type") != "foreground-assisted":
    raise SystemExit(f"expected Windows type foreground-assisted, got {caps}")

result = module.run_action_plan(request, plan, root, "explicit-test-token")
if result.get("status") != "action_plan_completed":
    raise SystemExit(f"expected Windows action_plan_completed, got {result}")
if calls != [("activate",), ("open", "https://example.invalid/readonly")]:
    raise SystemExit(f"unexpected Windows adapter calls: {calls}")

interactive_request = dict(request)
interactive_request["allowed_actions"] = ["navigate", "click", "type", "hotkey"]
interactive_request["max_actions"] = 4
interactive_plan = {
    "actions": [
        {
            "action": "navigate",
            "requires_confirmation": True,
            "target_description": "requested_url",
            "value": "https://example.invalid/readonly",
        },
        {"action": "click", "requires_confirmation": True, "target_description": "editor", "x": 10, "y": 20},
        {
            "action": "type",
            "requires_confirmation": True,
            "target_description": "editor",
            "value": "Windows foreground adapter test input",
        },
        {"action": "hotkey", "requires_confirmation": True, "target_description": "move focus", "value": "tab"},
    ],
    "max_actions": 4,
    "proposal_only": False,
}
calls.clear()
module.execute_click_windows = lambda item: calls.append(("click", item.get("x"), item.get("y"))) or {"status": "action_executed"}
module.execute_type_windows = lambda item, req: calls.append(("type", len(item.get("value", "")))) or {
    "status": "action_executed",
    "clipboard_restored": True,
}
module.execute_hotkey_windows = lambda item: calls.append(("hotkey", item.get("value"))) or {"status": "action_executed"}
interactive_result = module.run_action_plan(interactive_request, interactive_plan, root, "explicit-test-token")
if interactive_result.get("status") != "action_plan_completed":
    raise SystemExit(f"expected Windows interactive action_plan_completed, got {interactive_result}")
if calls != [
    ("open", "https://example.invalid/readonly"),
    ("click", 10, 20),
    ("type", len("Windows foreground adapter test input")),
    ("hotkey", "tab"),
]:
    raise SystemExit(f"unexpected Windows interactive adapter calls: {calls}")
action_log = json.loads((Path(interactive_result["artifact_dir"]) / "action-log.json").read_text(encoding="utf-8"))
if "Windows foreground adapter test input" in json.dumps(action_log, ensure_ascii=False):
    raise SystemExit("Windows action log must not contain raw typed value")

blocked_plan = {
    "actions": [{"action": "click", "requires_confirmation": True, "target_description": "editor", "x": 10, "y": 20}],
    "max_actions": 1,
    "proposal_only": False,
}
blocked_request = dict(interactive_request)
blocked_request["max_actions"] = 1
blocked_result = module.run_action_plan(blocked_request, blocked_plan, root, "explicit-test-token")
if blocked_result.get("status") != "manual_fallback_required":
    raise SystemExit(f"expected Windows pre-navigation interaction block, got {blocked_result}")
PY

for blocked_root in \
  "$repo_dir/codex_context/chrome-access-blocked-selftest" \
  "$skill_dir/chrome-access-blocked-selftest" \
  "$repo_dir/.git/chrome-access-blocked-selftest"; do
  rm -rf "$blocked_root"
  python3 "$cli" observe-foreground-page \
    --request "$readonly_request" \
    --artifact-root "$blocked_root" \
    --format json > "$tmp_root/artifact-root-blocked.out.json"
  require_json_status "$tmp_root/artifact-root-blocked.out.json" artifact_root_blocked download_policy_required
  [[ ! -e "$blocked_root" ]] || fail "blocked artifact root unexpectedly created files: $blocked_root"
done

WUYONG_CHROME_ACCESS_FORCE_MANUAL_FALLBACK=1 python3 "$cli" capture-visible-text \
  --request "$readonly_request" \
  --artifact-root "$artifact_root" \
  --format json > "$tmp_root/capture-visible-text.out.json"
require_json_status "$tmp_root/capture-visible-text.out.json" manual_copy_required page_observed

python3 - "$cli" <<'PY'
import importlib.util
import sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("chrome_access", Path(sys.argv[1]))
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(module)
summary = module.visible_text_summary_payload("hello\ntoken=token_secret_value\nset-cookie: cookie_secret_value")
if not summary["sensitive_text_markers_detected"]:
    raise SystemExit("expected sensitive marker detection")
if "token_secret_value" in summary["safe_excerpt"] or "cookie_secret_value" in summary["safe_excerpt"]:
    raise SystemExit("safe excerpt leaked raw credential marker")
PY

python3 - "$readonly_request" "$tmp_root/disallowed-domain.json" <<'PY'
import json
import sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
data["requested_url"] = "https://not-allowed.invalid/readonly"
Path(sys.argv[2]).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
PY
python3 "$cli" validate-request --request "$tmp_root/disallowed-domain.json" --format json > "$tmp_root/disallowed-domain.out.json"
require_json_status "$tmp_root/disallowed-domain.out.json" domain_not_allowed

python3 - "$readonly_request" "$tmp_root/raw-cookie.json" <<'PY'
import json
import sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
data["allow_raw_cookie_export"] = True
Path(sys.argv[2]).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
PY
python3 "$cli" validate-request --request "$tmp_root/raw-cookie.json" --format json > "$tmp_root/raw-cookie.out.json"
require_json_status "$tmp_root/raw-cookie.out.json" raw_credential_export_blocked

python3 - "$readonly_request" "$tmp_root/raw-token.json" <<'PY'
import json
import sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
data["allow_raw_token_export"] = True
Path(sys.argv[2]).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
PY
python3 "$cli" validate-request --request "$tmp_root/raw-token.json" --format json > "$tmp_root/raw-token.out.json"
require_json_status "$tmp_root/raw-token.out.json" raw_credential_export_blocked

for key_status in \
  "allow_cookie_read:credential_policy_required" \
  "allow_storage_read:storage_raw_export_blocked" \
  "allow_password_read:password_read_blocked" \
  "allow_form_submit:form_submit_blocked" \
  "destructive_actions_allowed:destructive_action_blocked"; do
  key="${key_status%%:*}"
  status="${key_status##*:}"
  python3 - "$readonly_request" "$tmp_root/$key.json" "$key" <<'PY'
import json
import sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
data[sys.argv[3]] = True
Path(sys.argv[2]).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
PY
  python3 "$cli" validate-request --request "$tmp_root/$key.json" --format json > "$tmp_root/$key.out.json"
  require_json_status "$tmp_root/$key.out.json" "$status"
done

credential_request="$skill_dir/selftests/sample-credential-inspection-request.json"
python3 "$cli" inspect-credentials-redacted \
  --request "$credential_request" \
  --artifact-root "$artifact_root" \
  --format json > "$tmp_root/credential.out.json"
require_json_status "$tmp_root/credential.out.json" credential_inspection_not_supported manual_confirmation_required

python3 - "$readonly_request" "$tmp_root/download-missing.json" <<'PY'
import json
import sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
data["allow_download"] = True
data["allowed_actions"] = ["activate-chrome", "navigate", "download-file"]
data["explicit_download_urls"] = []
Path(sys.argv[2]).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
PY
python3 "$cli" validate-request --request "$tmp_root/download-missing.json" --format json > "$tmp_root/download-missing.out.json"
require_json_status "$tmp_root/download-missing.out.json" download_policy_required

python3 - "$skill_dir/selftests/sample-download-request.json" "$tmp_root/high-risk.json" <<'PY'
import json
import sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
data["requested_url"] = "https://example.invalid/files/tool.zip"
data["explicit_download_urls"] = ["https://example.invalid/files/tool.zip"]
Path(sys.argv[2]).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
PY
python3 "$cli" validate-request --request "$tmp_root/high-risk.json" --format json > "$tmp_root/high-risk.out.json"
require_json_status "$tmp_root/high-risk.out.json" high_risk_download_blocked

python3 "$cli" download-file \
  --request "$skill_dir/selftests/sample-download-request.json" \
  --artifact-root "$artifact_root" \
  --format json > "$tmp_root/download.out.json"
require_json_status "$tmp_root/download.out.json" browser_download_manual_confirmation_required

printf 'downloaded report body\n' > "$tmp_root/downloaded-report.txt"
python3 "$cli" finalize-download \
  --request "$skill_dir/selftests/sample-download-request.json" \
  --downloaded-file "$tmp_root/downloaded-report.txt" \
  --artifact-root "$artifact_root" \
  --format json > "$tmp_root/finalize-download.out.json"
require_json_status "$tmp_root/finalize-download.out.json" download_finalized
python3 - "$artifact_root" <<'PY'
import json
import sys
from pathlib import Path
manifests = list(Path(sys.argv[1]).glob("chrome-access/*/download-manifest.json"))
if not manifests:
    raise SystemExit("download manifest missing")
data = json.loads(manifests[0].read_text(encoding="utf-8"))
entries = data.get("downloads") or []
finalized = [entry for entry in entries if entry.get("source") == "user-confirmed-file"]
if not finalized:
    raise SystemExit("finalized download entry missing")
entry = finalized[-1]
if not entry.get("sha256") or not isinstance(entry.get("size"), int):
    raise SystemExit("finalized download missing size/sha256")
if "downloaded report body" in json.dumps(data, ensure_ascii=False):
    raise SystemExit("download manifest must not contain file body")
PY

printf 'echo blocked\n' > "$tmp_root/downloaded-tool.sh"
python3 "$cli" finalize-download \
  --request "$skill_dir/selftests/sample-download-request.json" \
  --downloaded-file "$tmp_root/downloaded-tool.sh" \
  --artifact-root "$artifact_root" \
  --format json > "$tmp_root/finalize-high-risk.out.json"
require_json_status "$tmp_root/finalize-high-risk.out.json" high_risk_download_blocked

python3 "$cli" finalize-download \
  --request "$skill_dir/selftests/sample-download-request.json" \
  --downloaded-file "$repo_dir/codex_context/chrome-access-blocked-download.txt" \
  --artifact-root "$artifact_root" \
  --format json > "$tmp_root/finalize-codex-context.out.json"
require_json_status "$tmp_root/finalize-codex-context.out.json" artifact_root_blocked download_policy_required

python3 "$cli" run-action-plan \
  --request "$readonly_request" \
  --action-plan "$skill_dir/selftests/sample-assisted-action-plan.json" \
  --artifact-root "$artifact_root" \
  --format json > "$tmp_root/action-proposal.out.json"
require_json_status "$tmp_root/action-proposal.out.json" action_plan_proposal_ready

python3 "$cli" run-action-plan \
  --request "$readonly_request" \
  --action-plan "$skill_dir/selftests/sample-blocked-sensitive-action.json" \
  --artifact-root "$artifact_root" \
  --user-confirmation-token explicit-test-token \
  --format json > "$tmp_root/action-click-blocked.out.json"
require_json_status "$tmp_root/action-click-blocked.out.json" click_action_blocked

python3 "$cli" start-readonly-worker \
  --request "$readonly_request" \
  --worker-request "$skill_dir/selftests/sample-readonly-worker-request.json" \
  --artifact-root "$artifact_root" \
  --format json > "$tmp_root/worker.out.json"
require_json_status "$tmp_root/worker.out.json" readonly_worker_request_ready host_capability_required

python3 "$cli" start-readonly-worker \
  --request "$readonly_request" \
  --worker-request "$skill_dir/selftests/sample-readonly-worker-forbidden-inputs-ok.json" \
  --artifact-root "$artifact_root" \
  --format json > "$tmp_root/worker-forbidden-inputs-ok.out.json"
require_json_status "$tmp_root/worker-forbidden-inputs-ok.out.json" readonly_worker_request_ready host_capability_required

python3 "$cli" start-readonly-worker \
  --request "$readonly_request" \
  --worker-request "$skill_dir/selftests/sample-readonly-worker-raw-token-blocked.json" \
  --artifact-root "$artifact_root" \
  --format json > "$tmp_root/worker-raw-token-blocked.out.json"
require_json_status "$tmp_root/worker-raw-token-blocked.out.json" worker_raw_credential_input_blocked

for field in allowed_inputs notes extra_payload; do
  python3 - "$skill_dir/selftests/sample-readonly-worker-request.json" "$tmp_root/worker-$field-blocked.json" "$field" <<'PY'
import json
import sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
field = sys.argv[3]
if field == "allowed_inputs":
    data[field].append("raw_token")
elif field == "notes":
    data[field] = "please inspect token_secret_value"
else:
    data[field] = {"source": "authorization header bearer token_secret_value"}
Path(sys.argv[2]).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
PY
  python3 "$cli" start-readonly-worker \
    --request "$readonly_request" \
    --worker-request "$tmp_root/worker-$field-blocked.json" \
    --artifact-root "$artifact_root" \
    --format json > "$tmp_root/worker-$field-blocked.out.json"
  require_json_status "$tmp_root/worker-$field-blocked.out.json" worker_raw_credential_input_blocked
done

python3 "$cli" export-observation-summary \
  --observation "$skill_dir/selftests/sample-page-observation.json" \
  --format json > "$tmp_root/summary.out.json"
require_json_status "$tmp_root/summary.out.json" observation_summary_exported

python3 - "$capability_json" <<'PY'
import json
import sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
if data["module"]["version"] != "0.2":
    raise SystemExit("chrome access capability version must be 0.2")
if data["routing"]["public_menu_visible"] is not False:
    raise SystemExit("chrome access must not be public menu visible")
if data["module"]["public_discoverable"] is not False:
    raise SystemExit("chrome access module must not be public discoverable")
if data["routing"]["public_discoverable"] is not False:
    raise SystemExit("chrome access routing must not be public discoverable")
PY

if grep -niE 'BaseHTTPRequestHandler|ThreadingHTTPServer|http\.server|socketserver|selenium|playwright|pyautogui|remote-debugging-port|tmux' "$skill_dir/scripts/chrome_access.py" >/tmp/wuyong-chrome-access-forbidden.txt; then
  cat /tmp/wuyong-chrome-access-forbidden.txt >&2
  fail "forbidden browser control plane implementation marker found"
fi

project_marker_pattern="$(printf '%s|%s|%s|%s' 'Open''Test' 'open''test' 'OPEN''_TEST' 'open''-test')"
if grep -RniE "$project_marker_pattern" "$skill_dir" >/tmp/wuyong-chrome-access-project-name.txt; then
  cat /tmp/wuyong-chrome-access-project-name.txt >&2
  fail "forbidden concrete project marker found"
fi

if [[ -d "$repo_dir/codex_context" ]] && find "$repo_dir/codex_context" -path '*chrome-access*' -print -quit | grep -q .; then
  fail "chrome-access raw artifacts must not be written under codex_context"
fi

if grep -RniE 'credential_secret_value|token_secret_value|cookie_secret_value|authorization: bearer|set-cookie:' "$artifact_root" >/tmp/wuyong-chrome-access-secret.txt 2>/dev/null; then
  cat /tmp/wuyong-chrome-access-secret.txt >&2
  fail "raw credential marker found in artifacts"
fi

if [[ -d "$repo_dir/codex_context" ]] && find "$repo_dir/codex_context" -path '*chrome-access-blocked-selftest*' -print -quit | grep -q .; then
  fail "artifact root guard created blocked codex_context path"
fi

if [[ "${CHROME_ACCESS_E2E:-}" == "1" ]]; then
  if [[ -z "${CHROME_ACCESS_E2E_URL:-}" ]]; then
    echo "SKIP: CHROME_ACCESS_E2E_URL not set"
  else
    python3 - "$readonly_request" "$tmp_root/e2e-request.json" "$CHROME_ACCESS_E2E_URL" <<'PY'
import json
import sys
from pathlib import Path
from urllib.parse import urlparse
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
url = sys.argv[3]
host = urlparse(url).hostname or ""
data["requested_url"] = url
data["allowed_domains"] = [host]
data["allowed_url_prefixes"] = [url]
Path(sys.argv[2]).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
PY
    python3 "$cli" open-url-foreground --request "$tmp_root/e2e-request.json" --artifact-root "$artifact_root" --format json >/tmp/wuyong-chrome-access-e2e-open.json
    python3 "$cli" observe-foreground-page --request "$tmp_root/e2e-request.json" --artifact-root "$artifact_root" --format json >/tmp/wuyong-chrome-access-e2e-observe.json
  fi
else
  echo "SKIP: Chrome E2E disabled; set CHROME_ACCESS_E2E=1 and CHROME_ACCESS_E2E_URL to run"
fi

cd "$repo_dir"
python3 scripts/build_internal_module_registry.py --check >/dev/null
python3 scripts/wuyong_skill_versions.py verify >/dev/null
python3 scripts/validate_skill_capabilities.py >/dev/null

echo "PASS: wuyong-chrome-access self-test"
