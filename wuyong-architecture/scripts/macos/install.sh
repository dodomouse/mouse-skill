#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"
skill_name="$(basename "$skill_dir")"
scope="user"
mode="link"

usage() {
  cat <<'EOF'
Usage: install.sh [--scope user|codex-home|claude-home|gemini-home|repo] [--link|--copy]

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
  repo) echo "Repo-scope install is intentionally not automatic."; echo "To use repo-local skills, point Codex, Claude Code, or Gemini at: $skill_dir"; exit 0 ;;
  *) echo "Unsupported --scope: $scope" >&2; exit 2 ;;
esac
dest_dir="$dest_root/$skill_name"
mkdir -p "$dest_root"
if [[ -e "$dest_dir" || -L "$dest_dir" ]]; then
  existing="$(cd "$dest_dir" 2>/dev/null && pwd -P || true)"
  source="$(cd "$skill_dir" && pwd -P)"
  if [[ "$existing" == "$source" ]]; then echo "$skill_name is already installed at: $dest_dir"; exit 0; fi
  rm -rf "$dest_dir"
fi
if [[ "$mode" == "copy" ]]; then cp -R "$skill_dir" "$dest_dir"; elif ! ln -s "$skill_dir" "$dest_dir"; then cp -R "$skill_dir" "$dest_dir"; fi
echo "Installed $skill_name at: $dest_dir"
echo "Restart or re-run Codex, Claude Code, or Gemini to pick up the new skill."
