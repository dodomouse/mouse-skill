#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../.."
python3 test/test_check_version_skill.py
