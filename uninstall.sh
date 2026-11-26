#!/usr/bin/env bash
set -euo pipefail

for arg in "$@"; do
  case "$arg" in
    --help|-h)
      cat <<'HELP'
用法：bash uninstall.sh [选项]

卸载指定安装根中的 wuyong-* 技能及本工程管理的配套软件。
  --scope user|codex-home|claude-home|gemini-home|repo|all  安装范围，默认 user；all 检查当前用户的各技能根
  --target-root <目录>             指定单个技能安装根，不与 all 合用
  --dry-run                       只预览待卸载项目，不修改文件
  --format text|json              输出格式，默认 text
  -h, --help                       显示帮助，不执行卸载

链接只移除链接本身；共享 Python、Node.js、uv 和其他技能保持不变。
Windows 请使用 uninstall.bat。
HELP
      exit 0
      ;;
  esac
done

case "$(uname -s)" in
  Darwin|Linux) ;;
  *)
    echo "当前系统请使用 uninstall.bat。" >&2
    exit 1
    ;;
esac

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 &&
     "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)' >/dev/null 2>&1; then
    exec "$candidate" -X utf8 -B "$script_dir/scripts/uninstall.py" "$@"
  fi
done

echo "卸载需要 Python 3；未找到可用的 python3 或 python。" >&2
exit 127
