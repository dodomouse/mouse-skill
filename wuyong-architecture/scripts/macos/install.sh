#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/../.." && pwd)"
skill_name="$(basename "$skill_dir")"
scope="user"
mode="link"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --scope) shift; scope="${1:?--scope requires a value}" ;;
    --scope=*) scope="${1#--scope=}" ;;
    --copy) mode="copy" ;;
    --link) mode="link" ;;
    *) echo "Unknown install option: $1" >&2; exit 2 ;;
  esac
  shift
done
case "$scope" in
  user) dest_root="${AISKILL_SKILLS_ROOT:-$HOME/.agents/skills}" ;;
  codex-home) dest_root="${CODEX_HOME:-$HOME/.codex}/skills" ;;
  repo) echo "Repo-scope install is intentionally not automatic."; echo "To use repo-local skills, point Codex/agent tooling at: $skill_dir"; exit 0 ;;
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
