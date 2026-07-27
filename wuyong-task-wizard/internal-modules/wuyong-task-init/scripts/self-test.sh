#!/usr/bin/env bash
set -euo pipefail

MODULE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

python3 -m py_compile "${MODULE_ROOT}"/scripts/*.py
python3 "${MODULE_ROOT}/selftests/test_task_init.py"
