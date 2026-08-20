#!/usr/bin/env bash
set -euo pipefail

module_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
repo_root="$(cd "$module_dir/../../.." && pwd)"

python3 "$module_dir/selftests/test_diagram_renderer.py"
python3 "$module_dir/selftests/test_diagram_validator.py"
python3 "$module_dir/selftests/test_diagram_patcher.py"
python3 "$module_dir/selftests/test_archify_adapter.py"
python3 "$module_dir/selftests/test_diagram_capability.py"
python3 "$module_dir/selftests/test_archify_boundary.py"
python3 "$module_dir/selftests/test_diagram_verification.py"
python3 "$module_dir/selftests/test_diagram_compatibility.py"
python3 "$module_dir/selftests/test_archify_e2e_runner.py"
python3 "$module_dir/selftests/test_agent_forward_smoke_runner.py"
python3 "$repo_root/test/test_public_diagram_activation.py"

echo "PASS wuyong-diagram-designer self-test"
