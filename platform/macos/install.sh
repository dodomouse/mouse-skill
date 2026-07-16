#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_dir="$(cd "$script_dir/../.." && pwd)"
external_dependency_mode="ensure"
skip_external_dependencies=false
if [[ "${WUYONG_SKIP_EXTERNAL_DEPENDENCIES:-0}" == "1" ]]; then
  skip_external_dependencies=true
fi
offline_external_dependencies=false
with_superpowers=false
superpowers_only=false
install_scope="user"
installer_args=()

while (($#)); do
  case "$1" in
    --skip-external-dependencies)
      skip_external_dependencies=true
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
    --with-superpowers)
      with_superpowers=true
      shift
      ;;
    --check-superpowers)
      with_superpowers=true
      superpowers_only=true
      external_dependency_mode="check"
      shift
      ;;
    --plan-superpowers-install)
      with_superpowers=true
      superpowers_only=true
      external_dependency_mode="plan"
      shift
      ;;
    --scope)
      if (($# < 2)); then
        echo "--scope requires user, codex-home, or repo" >&2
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
  user|codex-home|repo) ;;
  *)
    echo "Unsupported --scope: $install_scope. Expected user, codex-home, or repo." >&2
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
    "$repo_dir/scripts/external_dependency_bootstrap.py"
    --mode "$external_dependency_mode"
    --scope "$install_scope"
    --format text
  )
  if [[ "$offline_external_dependencies" == true ]]; then
    bootstrap_args+=(--offline)
  fi
  if [[ "$superpowers_only" == true ]]; then
    bootstrap_args+=(--provider superpowers)
  elif [[ "$with_superpowers" == true ]]; then
    bootstrap_args+=(--provider cli-anything --provider ralph-loop)
    bootstrap_args+=(--provider superpowers)
  fi
  "$python_cmd" "${bootstrap_args[@]}"
fi

if [[ "$external_dependency_mode" != "ensure" ]]; then
  exit 0
fi

if [[ "$install_scope" != "repo" ]]; then
  "$python_cmd" "$repo_dir/scripts/migrate_visible_skills.py" --apply
fi

installed_count=0
discoverable_skills="$("$python_cmd" "$repo_dir/scripts/wuyong_skill_versions.py" names --format lines)"
while IFS= read -r skill_name; do
  [[ -n "$skill_name" ]] || continue
  skill_dir="$repo_dir/$skill_name"
  install_script="$skill_dir/scripts/macos/install.sh"
  if [[ ! -f "$skill_dir/SKILL.md" || ! -f "$install_script" ]]; then
    echo "Missing discoverable skill installer for $skill_name" >&2
    exit 1
  fi
  bash "$install_script" "${installer_args[@]}"
  installed_count=$((installed_count + 1))
done <<< "$discoverable_skills"

echo "Installed $installed_count repo-managed discoverable wuyong skills for macOS. Restart or rerun Codex to refresh the skill index."
