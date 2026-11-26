#!/usr/bin/env bash
set -euo pipefail

for arg in "$@"; do
  case "$arg" in
    --help|-h)
      cat <<'HELP'
用法：bash install.sh [选项]

安装本工程的公开技能及固定版本配套软件。
  --scope user|codex-home|claude-home|gemini-home|repo  安装范围，默认 user
  --copy                        复制技能文件
  --link                        链接技能源码，默认方式
  --check-external-dependencies  只读检查现有安装
  --dry-run-external-dependencies  预览安装计划，不下载或写入
  --offline-cache <目录>        使用现有完整离线缓存
  -h, --help                    显示帮助，不执行安装

Windows 请使用 install.bat；卸载请使用 uninstall.sh 或 uninstall.bat。
HELP
      exit 0
      ;;
  esac
done

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
install_scope="user"
external_dependency_mode="ensure"
scan_args=("$@")
for ((i = 0; i < ${#scan_args[@]}; i++)); do
  case "${scan_args[$i]}" in
    --scope)
      if ((i + 1 >= ${#scan_args[@]})); then
        echo "--scope requires user, codex-home, claude-home, gemini-home, or repo" >&2
        exit 2
      fi
      install_scope="${scan_args[$((i + 1))]}"
      i=$((i + 1))
      ;;
    --check-external-dependencies)
      external_dependency_mode="check"
      ;;
    --plan-external-dependencies|--dry-run-external-dependencies)
      external_dependency_mode="plan"
      ;;
  esac
done

case "$install_scope" in
  user|codex-home|claude-home|gemini-home|repo)
    ;;
  *)
    echo "Unsupported --scope: $install_scope" >&2
    exit 2
    ;;
esac

case "$(uname -s)" in
  Darwin)
    target="$script_dir/platform/macos/install.sh"
    ;;
  Linux)
    target="$script_dir/platform/linux/install.sh"
    ;;
  *)
    echo "Unsupported POSIX platform: $(uname -s). Use platform/windows/install.ps1 on Windows." >&2
    exit 1
    ;;
esac

exec bash "$target" "$@"
