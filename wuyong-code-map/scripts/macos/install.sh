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

canonical_graph_ir="$dest_root/wuyong-task-wizard/internal-runtime/graph-ir/unified_graph_ir.py"
require_graph_ir_for_copy() {
  if [[ ! -f "$canonical_graph_ir" ]]; then
    echo "Copy installation of $skill_name requires wuyong-task-wizard in the same skills root: $canonical_graph_ir" >&2
    return 1
  fi
}

dest_dir="$dest_root/$skill_name"
mkdir -p "$dest_root"

path_exists() {
  [[ -e "$1" || -L "$1" ]]
}

lock_dir="$dest_root/.${skill_name}.install.lock"
backup_dir="$dest_root/.${skill_name}.install.backup"
staging_root=""
cleanup_install_state() {
  local original_status=$?
  local cleanup_failed=false
  trap - EXIT
  set +e
  if [[ -n "$staging_root" ]] && path_exists "$staging_root"; then
    rm -rf "$staging_root"
    if [[ $? -ne 0 ]]; then
      echo "Installer cleanup failed; recovery staging was preserved: $staging_root" >&2
      cleanup_failed=true
    fi
  fi
  if [[ "$cleanup_failed" == true ]]; then
    echo "Installer lock was preserved for fail-closed recovery: $lock_dir" >&2
  elif ! rmdir "$lock_dir" 2>/dev/null; then
    echo "Installer lock cleanup failed; manual recovery is required: $lock_dir" >&2
  fi
  exit "$original_status"
}
if ! mkdir "$lock_dir" 2>/dev/null; then
  echo "Active or stale installer lock requires manual recovery: $lock_dir" >&2
  exit 1
fi
trap cleanup_install_state EXIT
if path_exists "$backup_dir"; then
  echo "Previous installer backup requires manual recovery: $backup_dir" >&2
  exit 1
fi
for stale_path in "$dest_root/.${skill_name}.staging."* "$dest_root/.${skill_name}.install."*; do
  if path_exists "$stale_path" && [[ "$stale_path" != "$lock_dir" && "$stale_path" != "$backup_dir" ]]; then
    echo "Previous installer staging requires manual recovery: $stale_path" >&2
    exit 1
  fi
done

if path_exists "$dest_dir"; then
  existing="$(cd "$dest_dir" 2>/dev/null && pwd -P || true)"
  source="$(cd "$skill_dir" && pwd -P)"
  if [[ "$existing" == "$source" ]]; then
    echo "$skill_name is already installed at: $dest_dir"
    exit 0
  fi
fi

write_managed_marker() {
  local target_dir="$1"
  if [[ "$install_kind" == copy* ]]; then
    cat > "$target_dir/.aiskill-managed.json" <<EOF
{"schema_version":"1.0","repository":"dodomouse/aiskill","skill_name":"$skill_name","install_kind":"$install_kind","source_path":"$skill_dir"}
EOF
  fi
}

copy_install() {
  local target_dir="$1"
  require_graph_ir_for_copy
  cp -R "$skill_dir" "$target_dir"
  find "$target_dir" \( -name __pycache__ -o -name .pytest_cache -o -name _artifacts \) -type d -prune -exec rm -rf {} +
  find "$target_dir" -name .DS_Store -type f -exec rm -f {} +
  chmod +x "$target_dir"/scripts/*.sh "$target_dir"/scripts/macos/*.sh "$target_dir"/scripts/linux/*.sh "$target_dir"/scripts/*.py 2>/dev/null || true
}

staging_root="$(mktemp -d "$dest_root/.${skill_name}.staging.XXXXXX")"
candidate_dir="$staging_root/payload"

if [[ "$mode" == "copy" ]]; then
  copy_install "$candidate_dir"
  install_kind="copy"
else
  if ln -s "$skill_dir" "$candidate_dir" 2>/dev/null; then
    install_kind="symlink"
  else
    echo "Symlink failed for $skill_name; falling back to copy." >&2
    copy_install "$candidate_dir"
    install_kind="copy-fallback"
  fi
fi

write_managed_marker "$candidate_dir"

had_existing=false
if path_exists "$dest_dir"; then
  mv "$dest_dir" "$backup_dir"
  had_existing=true
fi
if mv "$candidate_dir" "$dest_dir"; then
  :
else
  promote_status=$?
  if [[ "$had_existing" == true ]]; then
    if path_exists "$dest_dir" || ! mv "$backup_dir" "$dest_dir"; then
      echo "Install promotion failed and backup restoration requires manual recovery: $backup_dir" >&2
    else
      echo "Install promotion failed; previous $skill_name install was restored." >&2
    fi
  fi
  exit "$promote_status"
fi
if [[ "$had_existing" == true ]]; then
  rm -rf "$backup_dir"
  echo "Uninstalled previous $skill_name install at: $dest_dir"
fi
rmdir "$staging_root"
staging_root=""
trap - EXIT
rmdir "$lock_dir"

echo "Installed $skill_name to: $dest_dir ($install_kind, scope=$scope)"
echo "Restart or re-run Codex, Claude Code, or Gemini to pick up the new skill."
