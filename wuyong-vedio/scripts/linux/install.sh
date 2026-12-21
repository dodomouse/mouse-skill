#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"
skill_name="$(basename "$skill_dir")"
scope="user"
mode="link"
dry_run=false

usage() {
  cat <<'EOF'
Usage: install.sh [--scope user|codex-home|claude-home|gemini-home|repo] [--link|--copy] [--dry-run]

Default scope is user: ${AISKILL_SKILLS_ROOT:-$HOME/.agents/skills}.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --scope)
      shift
      [[ $# -gt 0 ]] || { echo "--scope requires user, codex-home, claude-home, gemini-home, or repo" >&2; exit 2; }
      scope="$1"
      ;;
    --scope=*) scope="${1#--scope=}" ;;
    --dry-run) dry_run=true ;;
    --copy) mode="copy" ;;
    --link) mode="link" ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown install option: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

case "$scope" in
  user) dest_root="${AISKILL_SKILLS_ROOT:-$HOME/.agents/skills}" ;;
  codex-home) dest_root="${CODEX_HOME:-$HOME/.codex}/skills" ;;
  claude-home)
    claude_home="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
    dest_root="$claude_home/skills"
    ;;
  gemini-home)
    gemini_home="${GEMINI_CLI_HOME:-$HOME/.gemini}"
    dest_root="$gemini_home/skills"
    ;;
  repo)
    echo "Repo-scope install is intentionally not automatic."
    echo "Point Codex, Claude Code, or Gemini at this skill directory: $skill_dir"
    exit 0
    ;;
  *) echo "Unsupported --scope: $scope" >&2; exit 2 ;;
esac

if [[ "$dry_run" == true ]]; then
  echo "Would install $skill_name from: $skill_dir"
  echo "Selected destination: $dest_root/$skill_name ($mode, scope=$scope)"
  exit 0
fi

mkdir -p "$dest_root"
dest_dir="$dest_root/$skill_name"
lock_dir="$dest_root/.${skill_name}.install.lock"
backup_dir="$dest_root/.${skill_name}.install.backup"
staging_root=""

path_exists() { [[ -e "$1" || -L "$1" ]]; }

cleanup() {
  local original_status=$?
  trap - EXIT
  set +e
  if [[ -n "$staging_root" ]] && path_exists "$staging_root"; then
    rm -rf -- "$staging_root"
  fi
  rmdir -- "$lock_dir" 2>/dev/null || true
  exit "$original_status"
}

if ! mkdir -- "$lock_dir" 2>/dev/null; then
  echo "Active or stale installer lock requires manual recovery: $lock_dir" >&2
  exit 1
fi
trap cleanup EXIT

if path_exists "$backup_dir"; then
  echo "Previous installer backup requires manual recovery: $backup_dir" >&2
  exit 1
fi
for stale in "$dest_root/.${skill_name}.staging."*; do
  if path_exists "$stale"; then
    echo "Previous installer staging requires manual recovery: $stale" >&2
    exit 1
  fi
done

if path_exists "$dest_dir"; then
  existing="$(cd "$dest_dir" 2>/dev/null && pwd -P || true)"
  source_path="$(cd "$skill_dir" && pwd -P)"
  if [[ "$existing" == "$source_path" ]] && ! [[ "$mode" == "copy" && -L "$dest_dir" ]]; then
    echo "$skill_name is already installed at: $dest_dir"
    exit 0
  fi
fi

staging_root="$(mktemp -d "$dest_root/.${skill_name}.staging.XXXXXX")"
candidate_dir="$staging_root/payload"
install_kind=""
if [[ "$mode" == "copy" ]]; then
  cp -R -- "$skill_dir" "$candidate_dir"
  install_kind="copy"
else
  if ln -s -- "$skill_dir" "$candidate_dir" 2>/dev/null; then
    install_kind="symlink"
  else
    cp -R -- "$skill_dir" "$candidate_dir"
    install_kind="copy-fallback"
  fi
fi

if [[ "$install_kind" == copy* ]]; then
  find "$candidate_dir" \( -name __pycache__ -o -name .pytest_cache -o -name _artifacts \) -type d -prune -exec rm -rf -- {} +
  find "$candidate_dir" -name .DS_Store -type f -exec rm -f -- {} +
  chmod +x "$candidate_dir"/scripts/*.sh "$candidate_dir"/scripts/linux/*.sh "$candidate_dir"/scripts/macos/*.sh "$candidate_dir"/scripts/*.py 2>/dev/null || true
  python3 - "$candidate_dir/.aiskill-managed.json" "$skill_name" "$install_kind" "$skill_dir" <<'PYTHON'
import json
from pathlib import Path
import sys

marker, skill_name, install_kind, source_path = sys.argv[1:]
Path(marker).write_text(json.dumps({
    "schema_version": "1.0", "repository": "dodomouse/aiskill",
    "skill_name": skill_name, "install_kind": install_kind, "source_path": source_path,
}, ensure_ascii=False) + "\n", encoding="utf-8")
PYTHON
fi

had_existing=false
if path_exists "$dest_dir"; then
  mv -- "$dest_dir" "$backup_dir"
  had_existing=true
fi
if ! mv -- "$candidate_dir" "$dest_dir"; then
  if [[ "$had_existing" == true ]] && ! path_exists "$dest_dir"; then
    mv -- "$backup_dir" "$dest_dir" || true
  fi
  echo "Install promotion failed; inspect the retained backup if restoration also failed: $backup_dir" >&2
  exit 1
fi
if [[ "$had_existing" == true ]]; then
  rm -rf -- "$backup_dir"
fi
rmdir -- "$staging_root"
staging_root=""
trap - EXIT
rmdir -- "$lock_dir"

echo "Installed $skill_name to: $dest_dir ($install_kind, scope=$scope)"
echo "Restart or re-run Codex, Claude Code, or Gemini to pick up the new skill."
