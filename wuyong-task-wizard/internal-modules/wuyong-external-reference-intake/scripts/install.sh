#!/usr/bin/env bash
set -euo pipefail
echo "INTERNAL_MODULE_INSTALL_BLOCKED: wuyong-external-reference-intake is built into wuyong-task-wizard and is not installed as a visible skill. Install or update wuyong-task-wizard instead." >&2
exit 2
