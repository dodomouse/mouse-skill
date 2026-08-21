#!/usr/bin/env bash
set -euo pipefail

module_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

python3 "$module_dir/selftests/test_diagram_renderer.py"
python3 "$module_dir/selftests/test_diagram_validator.py"
python3 "$module_dir/selftests/test_diagram_patcher.py"
python3 "$module_dir/selftests/test_bundled_archify_entrypoint.py"
python3 "$module_dir/selftests/test_run_bundled_archify.py"

echo "PASS wuyong-diagram-designer self-test"
