#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_dir="$(cd "$script_dir/../.." && pwd)"
external_dependency_mode="ensure"
skip_external_dependencies=false
skip_legacy_providers=false
if [[ "${WUYONG_SKIP_EXTERNAL_DEPENDENCIES:-0}" == "1" ]]; then
  skip_external_dependencies=true
fi
offline_external_dependencies=false
offline_cache_path=""
install_mode="link"
install_scope="user"
installer_args=()

while (($#)); do
  case "$1" in
    --skip-external-dependencies)
      skip_external_dependencies=true
      shift
      ;;
    --skip-legacy-providers)
      skip_legacy_providers=true
      shift
      ;;
    --check-external-dependencies)
      external_dependency_mode="check"
      shift
      ;;
    --plan-external-dependencies|--dry-run-external-dependencies)
      external_dependency_mode="plan"
      shift
      ;;
    --offline-external-dependencies)
      offline_external_dependencies=true
      shift
      ;;
    --offline-cache)
      if (($# < 2)); then
        echo "--offline-cache requires a directory" >&2
        exit 2
      fi
      offline_external_dependencies=true
      offline_cache_path="$2"
      shift 2
      ;;
    --copy)
      install_mode="copy"
      installer_args+=("$1")
      shift
      ;;
    --link)
      install_mode="link"
      installer_args+=("$1")
      shift
      ;;
    --scope)
      if (($# < 2)); then
        echo "--scope requires user, codex-home, claude-home, gemini-home, or repo" >&2
        exit 2
      fi
      install_scope="$2"
      installer_args+=("$1" "$2")
      shift 2
      ;;
    *)
      installer_args+=("$1")
      shift
      ;;
  esac
done

# macOS still ships Bash 3.2, where expanding an empty array under `set -u`
# raises an unbound-variable error.  Passing the already-resolved scope keeps
# the child installer argv non-empty and makes the default path portable.
installer_args+=(--scope "$install_scope")

case "$install_scope" in
  user|codex-home|claude-home|gemini-home|repo) ;;
  *)
    echo "Unsupported --scope: $install_scope. Expected user, codex-home, claude-home, gemini-home, or repo." >&2
    exit 2
    ;;
esac

resolve_python3() {
  local candidate
  for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
      if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info.major >= 3 else 1)' >/dev/null 2>&1; then
        printf '%s\n' "$candidate"
        return 0
      fi
    fi
  done

  echo "Python 3 is required to read wuyong-skill-versions.md. Tried: python3, python." >&2
  return 127
}

python_cmd="$(resolve_python3)" || exit $?

if [[ "$skip_external_dependencies" != true ]]; then
  bootstrap_args=(
    "$repo_dir/scripts/provider_manager.py"
    --mode "$external_dependency_mode"
    --scope "$install_scope"
    --format text
    --install-skills
    --install-mode "$install_mode"
  )
  if [[ "$offline_external_dependencies" == true ]]; then
    offline_cache_path="${offline_cache_path:-${WUYONG_PROVIDER_OFFLINE_CACHE:-}}"
    if [[ -z "$offline_cache_path" ]]; then
      echo "Offline Provider installation requires --offline-cache <directory> or WUYONG_PROVIDER_OFFLINE_CACHE." >&2
      exit 2
    fi
    bootstrap_args+=(--offline --offline-cache "$offline_cache_path")
  fi
  if [[ "$skip_legacy_providers" == true ]]; then
    bootstrap_args+=(--skip-legacy-providers)
  fi
  "$python_cmd" "${bootstrap_args[@]}"
  exit 0
fi

if [[ "$external_dependency_mode" != "ensure" ]]; then
  exit 0
fi

if [[ "$install_scope" != "repo" ]]; then
  "$python_cmd" "$repo_dir/scripts/migrate_visible_skills.py" --apply
fi

installed_count=0
public_installable_skills="$("$python_cmd" "$repo_dir/scripts/wuyong_skill_versions.py" names --format lines)"
while IFS= read -r skill_name; do
  [[ -n "$skill_name" ]] || continue
  skill_dir="$repo_dir/$skill_name"
  install_script="$skill_dir/scripts/macos/install.sh"
  if [[ ! -f "$skill_dir/SKILL.md" || ! -f "$install_script" ]]; then
    echo "Missing public/installable skill installer for $skill_name" >&2
    exit 1
  fi
  WUYONG_SKIP_EXTERNAL_DEPENDENCIES=1 bash "$install_script" "${installer_args[@]}"
  installed_count=$((installed_count + 1))
done <<< "$public_installable_skills"

echo "Installed $installed_count repo-managed public/installable wuyong skills for macOS. Restart or reload Codex, Claude Code, or Gemini to refresh the skill index."
