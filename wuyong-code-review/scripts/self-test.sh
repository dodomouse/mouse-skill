#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/.." && pwd)"
exec python3 -X utf8 -B "$skill_dir/selftests/code_review_selftest.py" "$@"
