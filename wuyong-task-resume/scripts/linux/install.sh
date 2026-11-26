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

Default scope is user, which installs to ${AISKILL_SKILLS_ROOT:-$HOME/.agents/skills}.
Install wuyong-task-wizard beside this alias so the canonical snapshot tool is available.
Use --scope codex-home, claude-home, or gemini-home only when a profile-local install is intentional.
Use --scope repo to print repo-local guidance without writing into this repository.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --scope)
      shift
      if [[ $# -eq 0 ]]; then
        echo "--scope requires user, codex-home, claude-home, gemini-home, or repo" >&2
        exit 2
      fi
      scope="$1"
      ;;
    --scope=*)
      scope="${1#--scope=}"
      ;;
    --copy)
      mode="copy"
      ;;
    --link)
      mode="link"
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown install option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

case "$scope" in
  user)
    dest_root="${AISKILL_SKILLS_ROOT:-$HOME/.agents/skills}"
    ;;
  codex-home)
    codex_profile_root="${CODEX_HOME:-$HOME/.codex}"
    dest_root="$codex_profile_root/skills"
    ;;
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
    echo "Point Codex, Claude Code, or Gemini at: $skill_dir"
    exit 0
    ;;
  *)
    echo "Unsupported --scope: $scope" >&2
    exit 2
    ;;
esac

dest_dir="$dest_root/$skill_name"
mkdir -p "$dest_root"

if [[ -e "$dest_dir" || -L "$dest_dir" ]]; then
  existing="$(cd "$dest_dir" 2>/dev/null && pwd -P || true)"
  source="$(cd "$skill_dir" && pwd -P)"
  if [[ "$existing" == "$source" ]]; then
    echo "$skill_name is already installed at: $dest_dir"
    exit 0
  fi
  rm -rf "$dest_dir"
  echo "Uninstalled previous $skill_name install at: $dest_dir"
fi

copy_install() {
  cp -R "$skill_dir" "$dest_dir"
  find "$dest_dir" \( -name __pycache__ -o -name .pytest_cache -o -name _artifacts \) -type d -prune -exec rm -rf {} +
  find "$dest_dir" -name .DS_Store -type f -exec rm -f {} +
  chmod +x "$dest_dir"/scripts/*.sh "$dest_dir"/scripts/*.py 2>/dev/null || true
}

if [[ "$mode" == "copy" ]]; then
  copy_install
  install_kind="copy"
else
  if ln -s "$skill_dir" "$dest_dir" 2>/dev/null; then
    install_kind="symlink"
  else
    echo "Symlink failed for $skill_name; falling back to copy." >&2
    copy_install
    install_kind="copy-fallback"
  fi
fi

echo "Installed $skill_name to: $dest_dir ($install_kind, scope=$scope)"
echo "Ensure wuyong-task-wizard is installed beside it, then restart Codex, Claude Code, or Gemini."
