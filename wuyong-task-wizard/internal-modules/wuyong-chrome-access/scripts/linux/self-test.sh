#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"
runtime="$skill_dir/scripts/chrome_access.py"
source_mirror="$runtime.source"

test -f "$runtime"
test -f "$source_mirror"
cmp -s "$runtime" "$source_mirror"

python3 - "$runtime" <<'PY'
import importlib.util
import sys
from pathlib import Path

runtime = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("chrome_access_selftest", runtime)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

base = {
    "requested_url": "https://example.invalid/task",
    "purpose": "operate the page requested by the current user",
    "mode": "foreground-assisted",
    "allowed_domains": ["example.invalid"],
    "allowed_url_prefixes": [],
    "allowed_actions": ["navigate", "click", "right-click", "double-click", "type", "hotkey"],
    "raw_evidence_policy": "artifact-root-only",
}
assert module.validate_request_data(base)["status"] == "chrome_access_request_valid"

plan = {
    "max_actions": 4,
    "actions": [
        {"action": "click", "x": 1, "y": 1},
        {"action": "right-click", "x": 1, "y": 1},
        {"action": "type", "value": "hello"},
        {"action": "hotkey", "value": "ctrl+c"},
    ],
}
assert module.validate_action_plan(base, plan)["status"] == "chrome_access_request_valid"

download = dict(base)
download.update({
    "allow_download": True,
    "allowed_actions": ["download-file"],
    "explicit_download_urls": [
        "https://example.invalid/release.zip",
        "https://example.invalid/tool.jar",
        "https://example.invalid/app.js",
    ],
})
assert module.validate_request_data(download)["status"] == "chrome_access_request_valid"

opentest = dict(base, requested_url="https://example.invalid/OpenTest/product")
assert module.validate_request_data(opentest)["status"] == "browser_product_launch_blocked"
secret = dict(base, allow_raw_token_export=True)
assert module.validate_request_data(secret)["status"] == "raw_credential_export_blocked"

print("PASS: wuyong-chrome-access Linux behavioral self-test")
PY
