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
    codex_home="${CODEX_HOME:-$HOME/.codex}"
    dest_root="$codex_home/skills"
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
    echo "To use repo-local skills, point Codex, Claude Code, or Gemini at: $skill_dir"
    echo "To install user-scope: AISKILL_SKILLS_ROOT="$HOME/.agents/skills" bash "$script_dir/install.sh" --scope user"
    exit 0
    ;;
  *)
    echo "Unsupported --scope: $scope" >&2
    exit 2
    ;;
esac

dest_dir="$dest_root/$skill_name"
mkdir -p "$dest_root"

install_archify_companion() {
  local python_bin=""
  if command -v python3 >/dev/null 2>&1; then
    python_bin="$(command -v python3)"
  elif command -v python >/dev/null 2>&1 && python -c 'import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)' 2>/dev/null; then
    python_bin="$(command -v python)"
  else
    echo "Python 3 is required to verify the Provider Hub managed Archify runtime." >&2
    exit 1
  fi
  "$python_bin" "$skill_dir/internal-modules/wuyong-diagram-designer/scripts/diagram_design_resources.py" --skills-root "$dest_root" --mode ensure
  local repository_root
  repository_root="$(cd "$skill_dir/.." && pwd -P)"
  "$python_bin" "$skill_dir/scripts/install_archify_companion.py" \
    --skills-root "$dest_root" \
    --source "$repository_root/3rd-project/archify" \
    --manifest "$repository_root/3rd-project/archify.upstream.json" \
    --mode "$mode"
}

if [[ "${WUYONG_SKIP_EXTERNAL_DEPENDENCIES:-0}" != "1" ]]; then
  install_archify_companion
fi

if [[ -e "$dest_dir" || -L "$dest_dir" ]]; then
  existing="$(cd "$dest_dir" 2>/dev/null && pwd -P || true)"
  source="$(cd "$skill_dir" && pwd -P)"
  if [[ "$existing" == "$source" ]]; then
    if [[ "$mode" == "link" || ! -L "$dest_dir" ]]; then
      echo "$skill_name is already installed at: $dest_dir"
      exit 0
    fi
  fi
  rm -rf "$dest_dir"
  echo "Uninstalled previous $skill_name install at: $dest_dir"
fi

write_managed_marker() {
  if [[ "$install_kind" == copy* ]]; then
    cat > "$dest_dir/.aiskill-managed.json" <<EOF
{"schema_version":"1.0","repository":"dodomouse/aiskill","skill_name":"$skill_name","install_kind":"$install_kind","source_path":"$skill_dir"}
EOF
  fi
}

copy_install() {
  cp -R "$skill_dir" "$dest_dir"
  find "$dest_dir" \( -name __pycache__ -o -name .pytest_cache -o -name _artifacts \) -type d -prune -exec rm -rf {} +
  find "$dest_dir" -name .DS_Store -type f -exec rm -f {} +
  chmod +x "$dest_dir"/scripts/*.sh "$dest_dir"/scripts/macos/*.sh "$dest_dir"/scripts/linux/*.sh "$dest_dir"/scripts/*.py 2>/dev/null || true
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

write_managed_marker

echo "Installed $skill_name to: $dest_dir ($install_kind, scope=$scope)"
echo "Restart or re-run Codex, Claude Code, or Gemini to pick up the new skill."
