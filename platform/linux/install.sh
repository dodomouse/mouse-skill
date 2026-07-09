#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_dir="$(cd "$script_dir/../.." && pwd)"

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

"$python_cmd" "$repo_dir/scripts/migrate_visible_skills.py" --apply

installed_count=0
discoverable_skills="$("$python_cmd" "$repo_dir/scripts/wuyong_skill_versions.py" names --format lines)"
while IFS= read -r skill_name; do
  [[ -n "$skill_name" ]] || continue
  skill_dir="$repo_dir/$skill_name"
  install_script="$skill_dir/scripts/linux/install.sh"
  if [[ ! -f "$skill_dir/SKILL.md" || ! -f "$install_script" ]]; then
    echo "Missing discoverable skill installer for $skill_name" >&2
    exit 1
  fi
  bash "$install_script" "$@"
  installed_count=$((installed_count + 1))
done <<< "$discoverable_skills"

echo "Installed $installed_count repo-managed discoverable wuyong skills for Linux. Restart or rerun Codex to refresh the skill index."
