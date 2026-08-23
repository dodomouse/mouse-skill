#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
canonical_tmpdir="$(python3 -c 'import os, tempfile; print(os.path.realpath(tempfile.gettempdir()))')"
export TMPDIR="$canonical_tmpdir"
exec bash "$script_dir/../linux/self-test.sh" "$@"
